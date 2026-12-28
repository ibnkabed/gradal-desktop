package com.ibnkabed.gradalscan

import android.content.Context
import android.util.AtomicFile
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Everything the phone keeps, in one JSON file. The tests, classes and students come from the computer; the phone's own
 * work is the graded papers, which stay `waiting` until the computer says it has them.
 */
data class Db(
    val classes: List<SchoolClass> = emptyList(), val students: List<Student> = emptyList(), val quizzes: List<Quiz> = emptyList(), val scans: List<Scan> = emptyList(),
    val schoolName: String = "", val teacher: String = "", val rev: Int = 0, val epoch: String = "", val computer: Computer? = null,
) {
    fun json() = JSONObject().put("classes", JSONArray(classes.map { it.json() })).put("students", JSONArray(students.map { it.json() })).put("quizzes", JSONArray(quizzes.map { it.json() }))
        .put("scans", JSONArray(scans.map { it.json() })).put("schoolName", schoolName).put("teacher", teacher).put("rev", rev).put("epoch", epoch).put("computer", computer?.json())
    companion object {
        fun from(o: JSONObject) = Db(o.list("classes").map(SchoolClass::from), o.list("students").map(Student::from), o.list("quizzes").map(Quiz::from), o.list("scans").map(Scan::from),
            o.optString("schoolName"), o.optString("teacher"), o.optInt("rev"), o.optString("epoch"), o.optJSONObject("computer")?.let(Computer::from))
    }
}

/** What the scanner shows after a paper is saved. `again`: he already had a paper in this test, and the newest counts. */
data class ResultCard(val scanId: String, val quizName: String, val name: String, val known: Boolean, val score: String, val percent: Int, val again: Boolean)

class Store(val context: Context) {
    private val folder = File(context.filesDir, "scan").apply { File(this, "images").mkdirs() }
    private val file = AtomicFile(File(folder, "scan.json"))
    private val prefs = context.getSharedPreferences("app", Context.MODE_PRIVATE)
    private val lan = Lan(context)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var soon: Job? = null
    private fun layouts(name: String) = SheetLayouts(JSONObject(context.assets.open(name).use { String(it.readBytes()) }))
    val layout = layouts("sheet-layouts.json")
    val paperLayout = layouts("paper-layout.json")

    var db by mutableStateOf(runCatching { Db.from(JSONObject(String(file.readFully()))) }.getOrDefault(Db())); private set
    var syncing by mutableStateOf(false); private set
    var syncProblem by mutableStateOf<LinkProblem?>(null)
    var offeredLink by mutableStateOf<String?>(null)

    init { Lang.chosen = prefs.getString("language", "") ?: "" }

    fun choose(language: String) { Lang.chosen = language; prefs.edit().putString("language", language).apply() }

    private fun save(next: Db) {
        db = next
        val out = file.startWrite()
        try { out.write(next.json().toString().toByteArray()); file.finishWrite(out) } catch (e: java.io.IOException) { file.failWrite(out) }
    }

    fun imageFile(id: String) = File(folder, "images/$id.jpg")

    // reading

    val linked get() = db.computer != null
    val waiting get() = db.scans.count { it.waiting && !it.orphan }
    val classes get() = db.classes.filter { it.archived == null }.sortedWith(compareBy({ it.prefix }, { it.name }))
    val quizzes get() = db.quizzes.sortedWith(compareByDescending<Quiz> { it.date }.thenByDescending { it.code })
    fun quiz(id: String) = db.quizzes.firstOrNull { it.id == id }
    fun scan(id: String) = db.scans.firstOrNull { it.id == id && !it.deleted }
    fun student(id: String?) = id?.let { db.students.firstOrNull { s -> s.id == it } }
    fun className(id: String) = db.classes.firstOrNull { it.id == id }?.name ?: ""

    fun students(cls: SchoolClass) = db.students.filter { cls.id in it.classIds && if (cls.archived != null) it.archivedActive else it.archived == null && it.active }
        .sortedWith(compareBy({ it.order }, { it.name }))

    /** The test's classes; when none was chosen, every class with a student who has a paper. */
    fun classes(quiz: Quiz): List<SchoolClass> {
        val ids = quiz.classIds.toSet().takeIf { ids -> db.classes.any { it.id in ids } } ?: countedScans(quiz).mapNotNull { student(it.studentId) }.flatMap { it.classIds }.toSet()
        return db.classes.filter { it.id in ids }.sortedWith(compareBy({ it.prefix }, { it.name }))
    }

    /** Everyone a paper may belong to: the test's classes first. */
    fun studentsFor(quiz: Quiz) = db.students.filter { it.archived == null && it.active }.sortedWith(compareBy({ s -> s.classIds.none { it in quiz.classIds } }, { it.name }))

    /** The test's own classes first (this year's or not), then this year's lists. */
    fun studentFor(number: String, quiz: Quiz): Student? {
        if (number.isEmpty() || "?" in number) return null
        val same = db.students.filter { it.gradalId == number }
        val pool = same.filter { s -> s.classIds.any { it in quiz.classIds } }.ifEmpty { same.filter { it.archived == null } }
        return pool.firstOrNull { it.active } ?: pool.firstOrNull()
    }

    /** The newest paper of each student, and every paper whose student is not known. */
    fun countedScans(quiz: Quiz): List<Scan> {
        val seen = HashSet<String>()
        return db.scans.filter { it.quizId == quiz.id && !it.deleted }.sortedByDescending { it.scannedAt }.filter { it.studentId == null || seen.add(it.studentId) }
    }

    fun displayName(scan: Scan) = student(scan.studentId)?.name
        ?: if (scan.gradalId.isEmpty()) tr("بلا رقم", "No number") else tr("رقم غير معروف ${scan.gradalId}", "Unknown number ${scan.gradalId}")

    val scanGrids get() = db.quizzes.associate { it.code to (it.questionCount to it.bubbles.takeIf { _ -> it.sheetReady }) }

    // papers

    fun addScan(read: SheetRead, jpeg: ByteArray?): ResultCard? {
        val quiz = db.quizzes.firstOrNull { it.code == read.quizCode } ?: return null
        val student = studentFor(read.studentId, quiz)
        val again = student != null && db.scans.any { it.quizId == quiz.id && it.studentId == student.id && !it.deleted }
        val now = Stamp.now()
        var scan = Scan(quizId = quiz.id, studentId = student?.id, gradalId = read.studentId.filter { it.isDigit() }, answers = List(quiz.questionCount) { read.answers.getOrElse(it) { "" } },
            scannedAt = now, updatedAt = now, waiting = true)
        if (jpeg != null && runCatching { imageFile(scan.id).writeBytes(jpeg) }.isSuccess) scan = scan.copy(hasImage = true, newImage = true)
        save(db.copy(scans = db.scans + scan))
        syncSoon(3000)
        val g = Grading.grade(quiz, scan.answers)
        return ResultCard(scan.id, quiz.name, displayName(scan), student != null, ratio(fmt(g.first), fmt(g.second)), Math.round(percentOf(g)).toInt(), again)
    }

    /** The tests whose question paper can be graded. */
    val paperQuizzes get() = quizzes.filter { it.paperReady }

    /** The test's students in the order of their classes: whoever a question paper may belong to. */
    fun paperStudents(quiz: Quiz) = classes(quiz).ifEmpty { classes }.flatMap { students(it) }.distinctBy { it.id }

    /** A question paper, saved once all its pages are read; the teacher chose the student first. */
    fun addPaperScan(quiz: Quiz, student: Student, answers: List<String>, code: Int, jpeg: ByteArray?): Scan {
        val now = Stamp.now()
        var scan = Scan(quizId = quiz.id, studentId = student.id, gradalId = student.gradalId, answers = answers, scannedAt = now, updatedAt = now, paperCode = code, waiting = true)
        if (jpeg != null && runCatching { imageFile(scan.id).writeBytes(jpeg) }.isSuccess) scan = scan.copy(hasImage = true, newImage = true)
        save(db.copy(scans = db.scans + scan))
        syncSoon(3000)
        return scan
    }

    /** A paper entered by hand; nothing is kept until it is saved. */
    fun newScan(quiz: Quiz, student: Student): Scan {
        val now = Stamp.now()
        return Scan(quizId = quiz.id, studentId = student.id, gradalId = student.gradalId, answers = List(quiz.questionCount) { "" }, scannedAt = now, updatedAt = now, waiting = true)
    }

    fun saveScan(changed: Scan) {
        val old = db.scans.firstOrNull { it.id == changed.id }
        val s = changed.copy(edited = true, updatedAt = Stamp.after(changed.updatedAt), waiting = true, newImage = old?.newImage ?: false)
        save(db.copy(scans = if (old == null) db.scans + s else db.scans.map { if (it.id == s.id) s else it }))
        syncSoon(1000)
    }

    fun deleteScan(id: String) {
        imageFile(id).delete()
        save(db.copy(scans = db.scans.map { if (it.id == id) it.copy(deleted = true, newImage = false, waiting = true, updatedAt = Stamp.after(it.updatedAt)) else it }))
        syncSoon(1000)
    }

    // the computer

    suspend fun link(text: String) {
        val computer = lan.link(Invitation(text))
        val same = db.computer == null || db.computer?.id == computer.id
        if (!same) db.scans.forEach { imageFile(it.id).delete() }                 // another computer: its records replace the old one's
        save((if (same) db else Db()).copy(computer = computer, rev = 0, epoch = ""))
        sync()
    }

    /** Forgets the computer and everything that came from it. */
    fun unlink() {
        db.scans.forEach { imageFile(it.id).delete() }
        syncProblem = null
        save(Db())
    }

    fun syncSoon(ms: Long) {
        if (!linked) return
        soon?.cancel()
        soon = scope.launch { delay(ms); launch { sync() } }                      // once begun, a sync is never cut short by the next paper
    }

    fun syncNow() { scope.launch { sync() } }

    suspend fun sync() {
        val computer = db.computer ?: return
        if (syncing) return
        syncing = true
        try {
            val host = lan.find(computer.hosts, computer.port, computer.id) ?: throw LinkError(LinkProblem.NOT_FOUND)
            do {
                val batch = db.scans.filter { it.waiting && !it.orphan }.take(8)
                val scans = withContext(Dispatchers.IO) {
                    batch.map { s -> s.sent().apply { if (s.newImage && imageFile(s.id).exists()) put("image", Base64.encodeToString(imageFile(s.id).readBytes(), Base64.NO_WRAP)) } }
                }
                val reply = lan.ask(computer, host, JSONObject().put("op", "sync").put("since", db.rev).put("epoch", db.epoch).put("now", Stamp.now()).put("scans", JSONArray(scans)))
                if (db.computer?.deviceId != computer.deviceId) return             // unlinked meanwhile
                if (!reply.has("records")) throw LinkError(LinkProblem.SERVER)
                val answered = reply.strings("accepted") + reply.strings("refused")
                apply(reply, batch)
                if (batch.isNotEmpty() && answered.isEmpty()) throw LinkError(LinkProblem.SERVER)
            } while (waiting > 0)
            save(db.copy(computer = computer.copy(hosts = (listOf(host) + computer.hosts).distinct().take(4), lastSync = Stamp.now())))
            syncProblem = null
        } catch (e: LinkError) { syncProblem = e.problem } catch (e: org.json.JSONException) { syncProblem = LinkProblem.SERVER } finally { syncing = false }
    }

    private fun apply(r: JSONObject, sent: List<Scan>) {
        val accepted = r.strings("accepted").toSet(); val refused = r.strings("refused").toSet(); val asked = sent.associateBy { it.id }
        var scans = db.scans.map { s ->
            val was = asked[s.id]
            when {
                was == null -> s
                s.id in refused -> s.copy(orphan = true)
                s.id in accepted -> s.copy(newImage = false, waiting = s.updatedAt != was.updatedAt)      // unless changed while it travelled
                else -> s
            }
        }
        var next = db
        if (r.optBoolean("full")) {
            scans = scans.filter { it.waiting || it.orphan }
            val needed = scans.map { it.quizId }.toSet()
            next = next.copy(classes = emptyList(), students = emptyList(), quizzes = next.quizzes.filter { it.id in needed })
        }
        val records = r.getJSONObject("records")
        fun <T> merge(old: List<T>, kind: String, id: (T) -> String, make: (JSONObject) -> T, keep: Set<String> = emptySet()): List<T> {
            val map = LinkedHashMap<String, T>(); old.forEach { map[id(it)] = it }
            for (o in records.list(kind)) { val key = o.getString("id"); if (key in keep) continue; if (o.optBoolean("deleted")) map.remove(key) else map[key] = make(o) }
            return map.values.toList()
        }
        save(next.copy(
            classes = merge(next.classes, "classes", { it.id }, SchoolClass::from), students = merge(next.students, "students", { it.id }, Student::from),
            quizzes = merge(next.quizzes, "quizzes", { it.id }, Quiz::from), scans = merge(scans, "scans", { it.id }, Scan::from, scans.filter { it.waiting }.map { it.id }.toSet()),
            rev = r.optInt("rev"), epoch = r.optString("epoch"),
            schoolName = r.optJSONObject("school")?.optString("schoolName") ?: next.schoolName, teacher = r.optJSONObject("school")?.optString("teacher") ?: next.teacher))
    }

    /** The photo of a paper graded on another phone, kept once fetched. */
    suspend fun fetchImage(id: String) {
        val computer = db.computer ?: return
        if (imageFile(id).exists()) return
        try {
            val host = lan.find(computer.hosts, computer.port, computer.id) ?: return
            val bytes = Base64.decode(lan.ask(computer, host, JSONObject().put("op", "image").put("scanId", id)).optString("image"), Base64.DEFAULT)
            if (bytes.isNotEmpty()) imageFile(id).writeBytes(bytes)
        } catch (e: LinkError) { /* shown without its photo */ }
    }

    // corrected papers

    /** The pages of the paper's correction copy: one, or a question paper's own pages. */
    fun gradedPages(scan: Scan, quiz: Quiz): Sequence<GradedPage.Page> {
        val earned = Grading.perQuestion(quiz, scan.answers); val g = Grading.grade(quiz, scan.answers)
        fun question(i: Int, bubbles: List<List<Double>>) = GradedPage.Question(bubbles, scan.answers.getOrElse(i) { "" }, quiz.key.getOrElse(i) { "" }, earned[i])
        val score = if (quiz.isArabic) "الدرجة" else "Score"
        val sheet = quiz.paperSheets.firstOrNull { it.code == scan.paperCode } ?: return sequenceOf(scan).map {
            GradedPage.Page(GrayJpeg.bitmap(imageFile(scan.id)), (0 until quiz.questionCount).map { question(it, quiz.bubbles.getOrElse(it) { emptyList() }) },
                g.first, g.second, score, if (quiz.isArabic) "أُدخلت هذه الورقة يدويًا" else "This paper was entered by hand")
        }
        return (0 until sheet.pages).asSequence().map { n ->
            GradedPage.Page(GrayJpeg.part(imageFile(scan.id), n, sheet.pages), sheet.indices(n).filter { it < quiz.questionCount }.map { question(it, sheet.questions[it].bubbles) },
                g.first, g.second, score, if (quiz.isArabic) "صورة هذه الورقة غير متاحة" else "No photo of this paper", if (n == 0) GradedPage.Place.PAPER_FIRST else GradedPage.Place.PAPER_NEXT)
        }
    }

    /** The correction copy for the screen, a question paper's pages under each other. */
    fun gradedImage(scan: Scan, quiz: Quiz) = GradedPage.column(gradedPages(scan, quiz).map { GradedPage.image(it, bubbleRadius) }.toList())

    val bubbleRadius get() = layout.bubbleDiameterMm / 2
}
