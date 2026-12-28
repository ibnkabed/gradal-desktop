package com.ibnkabed.gradalscan

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import java.util.UUID

/** Every word of the app in Arabic and English. The teacher can choose; otherwise the phone's language decides. */
object Lang {
    var chosen by mutableStateOf("")
    val current get() = chosen.ifEmpty { if (Locale.getDefault().language == "ar") "ar" else "en" }
    val isArabic get() = current == "ar"
}

fun tr(ar: String, en: String) = if (Lang.isArabic) ar else en

/** Counted nouns: Arabic has four forms (1, 2, 3–10, the rest), English two. */
private fun counted(n: Int, ar: List<String>, en: Pair<String, String>) = when {
    !Lang.isArabic -> "$n ${if (n == 1) en.first else en.second}"
    n == 1 -> ar[0]
    n == 2 -> ar[1]
    n % 100 in 3..10 -> "$n ${ar[2]}"
    else -> "$n ${ar[3]}"
}
fun papersWord(n: Int) = counted(n, listOf("ورقة واحدة", "ورقتان", "أوراق", "ورقة"), "paper" to "papers")
fun studentsWord(n: Int) = counted(n, listOf("طالب واحد", "طالبان", "طلاب", "طالبًا"), "student" to "students")
fun questionsWord(n: Int) = counted(n, listOf("سؤال واحد", "سؤالان", "أسئلة", "سؤالًا"), "question" to "questions")

/** A number and its total, left to right whatever the direction. */
fun ratio(a: String, b: String) = "\u2066$a / $b\u2069"

fun JSONArray.objects(): List<JSONObject> = (0 until length()).mapNotNull { optJSONObject(it) }
fun JSONObject.list(key: String): List<JSONObject> = optJSONArray(key)?.objects() ?: emptyList()
fun JSONObject.strings(key: String): List<String> = optJSONArray(key)?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
fun JSONObject.str(key: String): String? = if (has(key) && !isNull(key)) optString(key) else null
fun points3(a: JSONArray): List<List<List<Double>>> = (0 until a.length()).map { i ->
    val q = a.getJSONArray(i); (0 until q.length()).map { j -> val p = q.getJSONArray(j); (0 until p.length()).map { p.getDouble(it) } }
}

/** The records the computer sends (shared/PROTOCOL.md). Readers are lenient, so a newer computer never breaks the phone. */
data class SchoolClass(val id: String, val name: String, val prefix: Int, val archived: String?) {
    fun json() = JSONObject().put("id", id).put("name", name).put("prefix", prefix).put("archived", archived)
    companion object { fun from(o: JSONObject) = SchoolClass(o.getString("id"), o.optString("name"), o.optInt("prefix"), o.str("archived")) }
}

data class Student(val id: String, val classIds: List<String>, val name: String, val gradalId: String, val order: Int, val active: Boolean, val archived: String?, val archivedActive: Boolean) {
    fun json() = JSONObject().put("id", id).put("classIds", JSONArray(classIds)).put("name", name).put("gradalId", gradalId).put("order", order)
        .put("active", active).put("archived", archived).put("archivedActive", archivedActive)
    companion object {
        fun from(o: JSONObject) = Student(o.getString("id"), o.strings("classIds"), o.optString("name"), o.optString("gradalId"), o.optInt("order", 9999),
            o.optBoolean("active", true), o.str("archived"), o.optBoolean("archivedActive"))
    }
}

/**
 * One printed layout of the self-grading question paper (the computer lays it out): its own barcode code, and where each question's
 * bubbles sit on which page. A change that moves the bubbles gets a new code, so copies printed before it are still read
 * at their own places.
 */
data class PaperSheet(val code: Int, val version: Int, val pages: Int, val questions: List<Place>) {
    data class Place(val page: Int, val bubbles: List<List<Double>>)      // page from 1; A–D, or true / false -> [x, y] in mm

    /** The questions (from 0) of page n (from 0, as the barcode says it). */
    fun indices(n: Int) = questions.indices.filter { questions[it].page == n + 1 }

    fun json() = JSONObject().put("code", code).put("version", version).put("pages", pages).put("questions", JSONArray(questions.map { q ->
        JSONObject().put("page", q.page).put("bubbles", JSONArray(q.bubbles.map { JSONArray(it) })) }))
    companion object {
        fun from(o: JSONObject) = PaperSheet(o.getInt("code"), o.optInt("version"), o.optInt("pages", 1), o.getJSONArray("questions").objects().map { q ->
            val b = q.getJSONArray("bubbles")
            Place(q.optInt("page", 1), (0 until b.length()).map { i -> b.getJSONArray(i).let { p -> (0 until p.length()).map { p.getDouble(it) } } })
        })
    }
}

data class QuizSection(val name: String, val from: Int, val to: Int)

data class Quiz(
    val id: String, val code: Int, val name: String, val date: String, val classIds: List<String>, val language: String, val questionCount: Int,
    val bubbles: List<List<List<Double>>>, val key: List<String>, val points: List<Double>, val sections: List<QuizSection>,
    val paperSheets: List<PaperSheet> = emptyList(),      // the layouts its question paper was printed in, the current one last
) {
    val isArabic get() = language == "ar"
    val sheetReady get() = questionCount > 0 && bubbles.size >= questionCount
    val paperSheet get() = paperSheets.lastOrNull()
    val paperReady get() = paperSheet.let { it != null && it.questions.size == questionCount }
    val validSections get() = sections.filter { 1 <= it.from && it.from <= it.to && it.to <= questionCount }
    fun point(i: Int) = points.getOrElse(i) { 1.0 }

    fun json() = JSONObject().put("id", id).put("code", code).put("name", name).put("date", date).put("classIds", JSONArray(classIds)).put("language", language)
        .put("questionCount", questionCount).put("key", JSONArray(key)).put("points", JSONArray(points))
        .put("sheet", JSONObject().put("questionBubbles", JSONArray(bubbles.map { q -> JSONArray(q.map { JSONArray(it) }) })))
        .put("sections", JSONArray(sections.map { JSONObject().put("name", it.name).put("from", it.from).put("to", it.to) }))
        .put("paperSheets", JSONArray(paperSheets.map { it.json() }))

    companion object {
        fun from(o: JSONObject): Quiz {
            val key = o.strings("key")
            return Quiz(o.getString("id"), o.optInt("code"), o.optString("name"), o.optString("date"), o.strings("classIds"), o.optString("language", "ar"),
                o.optInt("questionCount", key.size), o.optJSONObject("sheet")?.optJSONArray("questionBubbles")?.let { runCatching { points3(it) }.getOrNull() } ?: emptyList(), key,
                o.optJSONArray("points")?.let { a -> (0 until a.length()).map { a.optDouble(it, 1.0) } } ?: emptyList(),
                o.list("sections").map { QuizSection(it.optString("name"), it.optInt("from"), it.optInt("to")) },
                o.list("paperSheets").mapNotNull { runCatching { PaperSheet.from(it) }.getOrNull() })
        }
    }
}

data class Scan(
    val id: String = UUID.randomUUID().toString(), val quizId: String, val studentId: String?, val gradalId: String,
    val answers: List<String>,                  // "" blank, "BD" more than one (never earns)
    val scannedAt: String, val updatedAt: String, val edited: Boolean = false, val hasImage: Boolean = false, val deleted: Boolean = false,
    val paperCode: Int? = null,                 // graded on the question paper printed in this layout; none for an answer sheet
    // the phone's own marks, never sent
    val waiting: Boolean = false,               // not on the computer yet
    val newImage: Boolean = false,              // its photo is not on the computer yet
    val orphan: Boolean = false,                // its test is no longer on the computer: kept here, not sent again
) {
    fun sent() = JSONObject().put("id", id).put("quizId", quizId).put("studentId", studentId).put("gradalId", gradalId).put("answers", JSONArray(answers))
        .put("scannedAt", scannedAt).put("updatedAt", updatedAt).put("edited", edited).put("deleted", deleted).apply { paperCode?.let { put("paperCode", it) } }
    fun json() = sent().put("hasImage", hasImage).put("waiting", waiting).put("newImage", newImage).put("orphan", orphan)
    companion object {
        fun from(o: JSONObject) = Scan(o.getString("id"), o.optString("quizId"), o.str("studentId"), o.optString("gradalId"), o.strings("answers"), o.optString("scannedAt"),
            o.optString("updatedAt"), o.optBoolean("edited"), o.optBoolean("hasImage"), o.optBoolean("deleted"), if (o.isNull("paperCode")) null else o.optInt("paperCode"), o.optBoolean("waiting"), o.optBoolean("newImage"), o.optBoolean("orphan"))
    }
}

/** ISO-8601 in UTC with milliseconds, as the computer writes them: comparing the texts compares the times. */
object Stamp {
    private val format = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).withZone(ZoneOffset.UTC)
    fun now(): String = format.format(Instant.now())
    private fun parse(s: String) = runCatching { Instant.parse(s) }.getOrNull()

    /** Now, and always later than the time before it. */
    fun after(old: String): String = format.format(maxOf(Instant.now(), (parse(old) ?: Instant.EPOCH).plusMillis(2)))

    fun shown(s: String): String = parse(s)?.let {
        DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withLocale(Locale.forLanguageTag(if (Lang.isArabic) "ar-u-nu-latn" else "en")).withZone(ZoneId.systemDefault()).format(it)
    } ?: "—"
}

/** Question i counts when key[i] is not empty; it earns points[i] when the answer is one letter that key[i] accepts. */
object Grading {
    val letters = listOf("A", "B", "C", "D")
    private val arabic = listOf("أ", "ب", "ج", "د")
    fun display(letter: String, language: String) = if (language != "ar") letter else arabic.getOrElse(letters.indexOf(letter)) { letter }
    fun isCorrect(answer: String, key: String) = answer.length == 1 && key.contains(answer)
    fun perQuestion(q: Quiz, answers: List<String>) = (0 until q.questionCount).map { if (isCorrect(answers.getOrElse(it) { "" }, q.key.getOrElse(it) { "" })) q.point(it) else 0.0 }
    fun perQuestionMax(q: Quiz) = (0 until q.questionCount).map { if (q.key.getOrElse(it) { "" }.isNotEmpty()) q.point(it) else 0.0 }
    fun grade(q: Quiz, answers: List<String>) = perQuestion(q, answers).sum() to perQuestionMax(q).sum()
}

/** 8, 7.5, 6.25 */
fun fmt(v: Double): String { val r = Math.round(v * 100) / 100.0; return if (r == Math.rint(r)) r.toLong().toString() else r.toString() }
fun percentOf(g: Pair<Double, Double>) = if (g.second > 0) g.first / g.second * 100 else 0.0
