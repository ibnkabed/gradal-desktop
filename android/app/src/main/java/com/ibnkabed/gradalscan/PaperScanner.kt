package com.ibnkabed.gradalscan

import android.graphics.Bitmap
import android.media.AudioManager
import android.media.ToneGenerator
import android.net.Uri
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.Camera
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What the camera saw of a question paper in one frame. */
sealed interface PageEvent {
    /** LOOKING: a first read, not agreed yet; AGREED: two reads agree (shown at once, while the still is taken); HELD: the same page is still in view. */
    enum class State { LOOKING, AGREED, HELD }
    data object Nothing : PageEvent
    /** The paper of the last student, or a page seen while none is wanted. */
    class Last(val corners: List<Pt>, val w: Int, val h: Int) : PageEvent
    class OtherQuiz(val corners: List<Pt>, val w: Int, val h: Int) : PageEvent
    class Page(val read: SheetRead, val state: State, val corners: List<Pt>, val w: Int, val h: Int) : PageEvent
    /** The agreed page with its review copy. */
    class Done(val read: SheetRead, val image: GrayImage) : PageEvent
}

/**
 * Reads question papers: the barcode says the printed layout and,
 * as its version, the page. Nothing is read without a target, which setTarget gives for one student at a time.
 */
class PaperAnalyzer(private val layouts: SheetLayouts, private val still: ((GrayImage?) -> Unit) -> Unit, private val onEvent: (PageEvent) -> Unit) : ImageAnalysis.Analyzer {
    /** Each printed layout's code and, by page, where its questions' bubbles are. */
    private var target: Map<Int, List<List<List<List<Double>>>>>? = null
    private var previousKey: String? = null
    private var lockedId: String? = null
    private var lastSeen = 0L
    private var pending: Any? = null
    /** After a student's paper, the camera waits until it is taken away, so it is never read as the next student's. */
    private var waitGone = false

    @Synchronized fun setTarget(value: Map<Int, List<List<List<List<Double>>>>>?, afterPaper: Boolean = false) {
        target = value
        waitGone = afterPaper && SystemClock.elapsedRealtime() - lastSeen < 700
        previousKey = null; pending = null; lockedId = null
    }

    override fun analyze(image: ImageProxy) { try { frame(SheetAnalyzer.luma(image)) } finally { image.close() } }

    @Synchronized fun frame(gray: GrayImage) {
        val now = SystemClock.elapsedRealtime()
        val located = SheetReader.locate(gray, layouts)
        if (located == null) {
            previousKey = null
            if (now - lastSeen > 700) lockedId = null
            if (now - lastSeen > 300) waitGone = false      // a quick swap to the next student's paper
            onEvent(PageEvent.Nothing); return
        }
        lastSeen = now
        if (pending != null) return          // the still of the agreed page is on its way
        val target = target
        if (target == null || waitGone) { onEvent(PageEvent.Last(located.corners, gray.width, gray.height)); return }
        val rows = target[located.code]?.getOrNull(located.version)
        if (rows == null) { previousKey = null; onEvent(PageEvent.OtherQuiz(located.corners, gray.width, gray.height)); return }
        val read = SheetReader.readBubbles(gray, layouts, located, rows.size, rows)
        val id = "${located.code}/${located.version}"
        fun tell(state: PageEvent.State) = onEvent(PageEvent.Page(read, state, located.corners, gray.width, gray.height))
        if (id == lockedId) { tell(PageEvent.State.HELD); return }
        lockedId = null
        val key = id + "|" + read.answers.joinToString(",")
        if (key != previousKey) { previousKey = key; tell(PageEvent.State.LOOKING); return }
        previousKey = null; lockedId = id
        tell(PageEvent.State.AGREED)
        val token = Any(); pending = token
        still { photo -> finish(token, photo, gray, read) }
    }

    @Synchronized private fun finish(token: Any, photo: GrayImage?, frame: GrayImage, read: SheetRead) {
        if (pending !== token) return
        val image = SheetAnalyzer.review(photo, frame, read, layouts)
        pending = null
        onEvent(PageEvent.Done(read, image))
    }
}

/** Grades one student's question paper: the student is picked first, the pages may come in any order. */
class PaperScan(private val store: Store, val quiz: Quiz, first: Student) {
    enum class Fault { WRONG, BLANK, DOUBLE }
    data class Wrong(val number: Int, val kind: Fault)
    class Page(val answers: List<String>, val wrong: List<Wrong>, val image: GrayImage?)      // no image while its still is on the way
    class Seen(val corners: List<Pt>, val w: Int, val h: Int, val marks: List<Pair<Int, Pt>> = emptyList())

    var student by mutableStateOf(first); private set
    var paper by mutableStateOf(quiz.paperSheet!!); private set      // the layout of the pages in hand
    var pages by mutableStateOf(mapOf<Int, Page>()); private set
    var saved by mutableStateOf<Scan?>(null); private set
    var seen by mutableStateOf<Seen?>(null); private set
    var status by mutableStateOf(""); private set
    var analyzer: PaperAnalyzer? = null
        set(v) { field = v; v?.setTarget(target) }
    var onAgreed = {}; var onSaved = {}
    private val target = quiz.paperSheets.associate { s -> s.code to (0 until s.pages).map { n -> s.indices(n).map { s.questions[it].bubbles } } }

    init { status = waiting() }

    private fun waiting(): String {
        val left = (0 until paper.pages).filter { it !in pages }
        return when { left.size < paper.pages -> left.firstOrNull()?.let { tr("وجّه الكاميرا إلى الصفحة ${it + 1}", "Point the camera at page ${it + 1}") } ?: ""
            paper.pages == 1 -> tr("وجّه الكاميرا إلى الورقة", "Point the camera at the paper"); else -> tr("وجّه الكاميرا إلى أي صفحة", "Point the camera at any page") }
    }

    /** The next student, or the same one again. */
    fun begin(next: Student) {
        student = next; pages = emptyMap(); saved = null; seen = null; status = tr("ضع ورقة ${next.name}", "Place the paper of ${next.name}")
        analyzer?.setTarget(target, afterPaper = true)
    }

    /** The page's wrong questions; a question with no key is not counted. */
    private fun wrong(read: SheetRead) = paper.indices(read.version).zip(read.answers).mapNotNull { (i, a) ->
        val key = quiz.key.getOrElse(i) { "" }
        if (key.isEmpty() || Grading.isCorrect(a, key)) null else Wrong(i + 1, if (a.isEmpty()) Fault.BLANK else if (a.length > 1) Fault.DOUBLE else Fault.WRONG)
    }

    /** Each wrong question's number on the paper's left strip, level with its bubbles. */
    private fun marks(list: List<Wrong>, read: SheetRead) = list.mapNotNull { w ->
        paper.questions[w.number - 1].bubbles.firstOrNull()?.let { w.number to read.homography.apply(15.7, it[1]) }
    }

    fun handle(e: PageEvent) {
        when (e) {
            PageEvent.Nothing -> { seen = null; if (saved == null) status = waiting() }
            is PageEvent.Last -> { seen = Seen(e.corners, e.w, e.h); if (saved == null) status = tr("ارفع الورقة السابقة، ثم ضع ورقة ${student.name}", "Take the last paper away, then place the paper of ${student.name}") }
            is PageEvent.OtherQuiz -> { seen = Seen(e.corners, e.w, e.h); status = tr("هذه ورقة اختبار آخر", "This is another test's paper") }
            is PageEvent.Page -> {
                if (saved != null) return
                var list = emptyList<Wrong>()
                when (e.state) {
                    PageEvent.State.LOOKING -> status = tr("ثبّت الجوال…", "Hold still…")
                    PageEvent.State.AGREED -> {
                        // a page printed in another layout of the same questions starts the paper again: its pages divide them differently
                        if (e.read.quizCode != paper.code) quiz.paperSheets.firstOrNull { it.code == e.read.quizCode }?.let { paper = it; pages = emptyMap() }
                        list = wrong(e.read)
                        pages = pages + (e.read.version to Page(e.read.answers, list, null))
                        status = tr("لحظة…", "One moment…"); onAgreed()
                    }
                    PageEvent.State.HELD -> if (e.read.quizCode == paper.code) pages[e.read.version]?.let { list = it.wrong; if (it.image != null) status = waiting() }
                }
                seen = Seen(e.corners, e.w, e.h, marks(list, e.read))
            }
            is PageEvent.Done -> {
                val page = pages[e.read.version]
                if (saved != null || e.read.quizCode != paper.code || page == null) return
                pages = pages + (e.read.version to Page(page.answers, page.wrong, e.image))
                status = waiting()
                finishIfComplete()
            }
        }
    }

    private fun finishIfComplete() {
        val images = (0 until paper.pages).map { pages[it]?.image ?: return }
        val answers = MutableList(paper.questions.size) { "" }
        for (n in 0 until paper.pages) paper.indices(n).zip(pages.getValue(n).answers).forEach { (i, a) -> answers[i] = a }
        analyzer?.setTarget(null)
        saved = store.addPaperScan(quiz, student, answers, paper.code, runCatching { GrayJpeg.encode(ReviewImage.column(images), 80) }.getOrNull())
        pages = pages.mapValues { Page(it.value.answers, it.value.wrong, null) }          // the picture is on disk now
        seen = null; status = ""; onSaved()
    }

    /** A page from a picture the teacher already took, read as the camera reads it; false when it is no page of this paper. */
    suspend fun read(picture: Bitmap, layouts: SheetLayouts): Boolean {
        val (read, image) = withContext(Dispatchers.Default) {
            val gray = GrayJpeg.gray(picture)
            val at = SheetReader.locate(gray, layouts) ?: return@withContext null
            val rows = target[at.code]?.getOrNull(at.version) ?: return@withContext null
            SheetReader.readBubbles(gray, layouts, at, rows.size, rows) to ReviewImage.warp(gray, at.h, layouts.pageWidthMm, layouts.pageHeightMm)
        } ?: return false
        handle(PageEvent.Page(read, PageEvent.State.AGREED, emptyList(), picture.width, picture.height))
        handle(PageEvent.Done(read, image))
        return true
    }

    val wrongAll get() = pages.values.flatMap { it.wrong }.sortedBy { it.number }
}

/** «Grade papers»: an answer sheet opens the camera at once; a question paper needs its student first. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GradingChoice(store: Store, nav: Nav, quizId: String?, close: () -> Unit) {
    val quizzes = store.paperQuizzes.filter { quizId == null || it.id == quizId }
    var choosing by remember { mutableStateOf(false) }
    fun pick(q: Quiz) { close(); nav.open(Screen.Pick(q.id)) }
    ModalBottomSheet(close, sheetState = rememberModalBottomSheetState(true), containerColor = MaterialTheme.colorScheme.background) {
        Column(Modifier.padding(horizontal = 16.dp).padding(bottom = 24.dp).navigationBarsPadding(), Arrangement.spacedBy(12.dp)) {
            Text(if (choosing) tr("أي اختبار؟", "Which test?") else tr("أي ورقة تصحح؟", "Which paper?"), fontSize = 21.sp, fontWeight = FontWeight.Bold)
            if (choosing) LazyColumn(Modifier.heightIn(max = 420.dp)) {
                item { Panel { quizzes.forEach { q -> Line(Modifier.testTag("test-${q.id}"), { pick(q) }) { Column(Modifier.weight(1f)) { Text(q.name, fontWeight = FontWeight.Bold); Text("${q.date} · ${questionsWord(q.questionCount)}", color = soft, fontSize = 14.sp) } } } } }
            } else {
                Way(Icons.Filled.Description, tr("ورقة الأسئلة", "Question paper"), tr("الدوائر بجانب البدائل. تختار الطالب، ثم تصوّر صفحاته بأي ترتيب.", "The circles are beside the options. Choose the student, then take the pages in any order."), "wayPaper") {
                    if (quizzes.size == 1) pick(quizzes[0]) else choosing = true
                }
                Way(Icons.Filled.Apps, tr("ورقة الإجابة", "Answer sheet"), tr("الجوال يعرف الاختبار والطالب منها.", "The phone knows the test and the student from it."), "waySheet") { close(); nav.open(Screen.Scanner) }
            }
        }
    }
}

@Composable
private fun Way(icon: ImageVector, title: String, text: String, tag: String, click: () -> Unit) = Panel {
    Line(Modifier.testTag(tag), click) {
        Icon(icon, null, Modifier.size(46.dp).background(MaterialTheme.colorScheme.primaryContainer, RoundedCornerShape(13.dp)).padding(11.dp), MaterialTheme.colorScheme.onPrimaryContainer)
        Column(Modifier.weight(1f).padding(vertical = 6.dp)) { Text(title, fontSize = 17.sp, fontWeight = FontWeight.Bold); Text(text, color = soft, fontSize = 14.sp) }
    }
}

/** Whose paper: the test's students by name or number, with the marks of those already graded. */
@Composable
fun PickScreen(store: Store, nav: Nav, quizId: String) {
    val quiz = store.quiz(quizId)?.takeIf { it.paperReady } ?: return Gone(nav)
    var search by remember { mutableStateOf("") }
    var asking by remember { mutableStateOf<Student?>(null) }
    val all = store.paperStudents(quiz); val papers = store.countedScans(quiz).associateBy { it.studentId }
    val wanted = search.trim()
    fun go(s: Student) = nav.open(Screen.PaperCamera(quiz.id, s.id))
    Page(tr("من صاحب الورقة؟", "Whose paper?"), nav::back) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize().testTag("pick"), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { Caption(tr("${quiz.name}: صُحح ${all.count { it.id in papers }} من ${all.size}", "${quiz.name}: ${all.count { it.id in papers }} of ${all.size} graded")) }
            item { Search(search, { search = it }, tr("بحث باسم الطالب أو رقمه", "Search by name or number")) }
            item {
                Panel {
                    all.filter { it.name.contains(wanted, true) || it.gradalId.startsWith(wanted) }.forEach { s ->
                        Line(click = { if (s.id in papers) asking = s else go(s) }) {
                            Text(s.gradalId, color = soft, fontSize = 14.sp); Text(s.name, Modifier.weight(1f))
                            papers[s.id]?.let { GradeText(Grading.grade(quiz, it.answers)) }
                        }
                    }
                    if (all.isEmpty()) Line { Text(tr("تأتي الفصول وأسماء الطلاب من الكمبيوتر.", "Classes and students come from the computer."), color = soft) }
                }
            }
        }
    }
    asking?.let { s ->
        AlertDialog({ asking = null }, { TextButton({ asking = null; go(s) }) { Text(tr("تصحيح من جديد", "Grade again"), fontWeight = FontWeight.Bold) } }, dismissButton = { TextButton({ asking = null }) { Text(tr("إلغاء", "Cancel")) } },
            title = { Text(s.name) }, text = { Text(tr("صُححت ورقته من قبل. تحل الدرجة الجديدة محل القديمة بعد تصوير الورقة كاملة.", "This paper was graded before. The new mark replaces the old one once the whole paper is taken."), fontSize = 16.sp) })
    }
}

/** The camera on one student's question paper: the name on top, the wrong questions in red, then the mark. */
@Composable
fun PaperCameraScreen(store: Store, nav: Nav, quizId: String, studentId: String) {
    val quiz = store.quiz(quizId)?.takeIf { it.paperReady } ?: return Gone(nav)
    val first = store.student(studentId) ?: return Gone(nav)
    val scan = remember { PaperScan(store, quiz, first) }
    val context = LocalContext.current; val scope = rememberCoroutineScope(); val view = LocalView.current; val haptic = LocalHapticFeedback.current
    val permission = cameraPermission()
    var torch by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    var still by remember { mutableStateOf<Bitmap?>(null) }
    var problem by remember { mutableStateOf("") }
    val gone = remember { java.util.concurrent.atomic.AtomicBoolean(false) }
    val beep = remember { runCatching { ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80) }.getOrNull() }
    DisposableEffect(Unit) {
        view.keepScreenOn = true
        scan.onAgreed = { still = null; problem = ""; haptic.performHapticFeedback(HapticFeedbackType.LongPress) }
        scan.onSaved = { beep?.startTone(ToneGenerator.TONE_PROP_ACK, 150) }
        onDispose { gone.set(true); view.keepScreenOn = false; beep?.release() }
    }
    fun read(list: List<Uri>) = scope.launch {
        for (uri in list) {
            if (scan.saved != null) break
            val picture = withContext(Dispatchers.IO) { PhotoReader.open(context, uri) }
            val good = picture != null && scan.read(picture, store.paperLayout)
            still = picture
            problem = if (good) "" else tr("لا صفحة من هذا الاختبار في الصورة. صوّر الصفحة كاملة بزواياها الأربع.", "No page of this test in the picture. Take the whole page with its four corners.")
        }
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(4)) { read(it) }
    LaunchedEffect(Unit) { (context as? MainActivity)?.testPages?.let { read(it.map { p -> Uri.fromFile(java.io.File(p)) }) } }
    val paper = scan.paper; val saved = scan.saved; val faint = Color.White.copy(alpha = .7f)
    Column(Modifier.fillMaxSize().background(Color.Black).systemBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            RoundButton(Icons.Filled.Close, tr("إغلاق", "Close"), "closePaper") { nav.back(); if (nav.stack.lastOrNull() is Screen.Pick) nav.back() }
            Column(Modifier.weight(1f)) {
                Text(scan.student.name, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 17.sp, maxLines = 1)
                Text(when { saved != null -> tr("حُفظت الورقة", "Saved"); paper.pages == 1 -> tr("صفحة واحدة", "One page"); else -> tr("صُوّر ${scan.pages.size} من ${paper.pages}", "${scan.pages.size} of ${paper.pages} pages") }, color = faint, fontSize = 14.sp)
            }
            if (saved == null) RoundButton(Icons.Filled.Photo, tr("من صورة", "From a picture"), "picture") { pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }
            RoundButton(if (torch) Icons.Filled.FlashlightOn else Icons.Filled.FlashlightOff, tr("الإضاءة", "Light")) { torch = !torch; camera?.cameraControl?.enableTorch(torch) }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (permission.granted) {
                val main = ContextCompat.getMainExecutor(context)
                CameraView(true, { camera = it }) { capture, executor ->
                    PaperAnalyzer(store.paperLayout, { takeStill(capture, executor, it) }) { e -> main.execute { if (!gone.get()) scan.handle(e) } }.also { a -> main.execute { scan.analyzer = a } }
                }
                scan.seen?.takeIf { it.corners.isNotEmpty() }?.let { Outline(it.corners, it.w, it.h); Marks(it) }
            }
            still?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize().background(Color.Black)) }
            if (permission.denied && still == null) Denied(Modifier.align(Alignment.Center))
            val status = problem.ifEmpty { if (saved == null) scan.status else "" }
            if (status.isNotEmpty()) Text(status, Modifier.align(Alignment.BottomCenter).padding(12.dp).background(Color.Black.copy(alpha = .7f), RoundedCornerShape(18.dp)).padding(horizontal = 18.dp, vertical = 10.dp),
                Color.White, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
        }
        if (scan.pages.isNotEmpty() || saved != null) Column(Modifier.fillMaxWidth().padding(16.dp).testTag(if (saved != null) "paperDone" else "paperPart"), Arrangement.spacedBy(10.dp)) {
            if (saved != null) Grading.grade(quiz, saved.answers).let { g ->
                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(ratio(fmt(g.first), fmt(g.second)), Modifier.testTag("paperMark"), Color.White, fontSize = 32.sp, fontWeight = FontWeight.Bold); Text("${Math.round(percentOf(g))}%", color = faint, fontSize = 20.sp)
                }
            }
            WrongNumbers(scan.wrongAll)
            if (saved != null) {
                val papers = store.countedScans(quiz).map { it.studentId }.toSet(); val all = store.paperStudents(quiz)
                val at = all.indexOfFirst { it.id == scan.student.id }
                val next = (all.drop(at + 1) + all.take(maxOf(at, 0))).firstOrNull { it.id !in papers }
                if (next != null) Button({ still = null; problem = ""; scan.begin(next) }, Modifier.fillMaxWidth().height(54.dp).testTag("nextStudent"), shape = RoundedCornerShape(15.dp)) { Text(tr("التالي: ${next.name}", "Next: ${next.name}"), fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 1) }
                else Text(tr("صُححت أوراق كل الطلاب", "Every student's paper is graded"), color = Color.White, fontWeight = FontWeight.Bold)
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    DarkButton(tr("مراجعة الورقة", "Review"), Modifier.weight(1f).testTag("review")) { nav.back(); nav.open(Screen.Paper(saved)) }
                    DarkButton(tr("إعادة التصوير", "Take again"), Modifier.weight(1f)) { still = null; scan.begin(scan.student) }
                }
            }
        }
    }
}

/** Each wrong question's number in red over the picture, level with its circles. */
@Composable
private fun Marks(s: PaperScan.Seen) = Canvas(Modifier.fillMaxSize()) {
    val k = minOf(size.width / s.w, size.height / s.h)
    val ox = (size.width - s.w * k) / 2; val oy = (size.height - s.h * k) / 2
    val text = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { color = android.graphics.Color.WHITE; textAlign = android.graphics.Paint.Align.CENTER; textSize = 15.sp.toPx(); typeface = android.graphics.Typeface.DEFAULT_BOLD }
    val red = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFD93025.toInt() }
    for ((n, p) in s.marks) {
        val x = ox + p.x.toFloat() * k; val y = oy + p.y.toFloat() * k
        val w = text.measureText("$n") / 2 + 5.dp.toPx(); val h = 10.dp.toPx()
        drawContext.canvas.nativeCanvas.apply { drawRoundRect(x - w, y - h, x + w, y + h, h, h, red); drawText("$n", x, y - (text.ascent() + text.descent()) / 2, text) }
    }
}

@Composable
private fun DarkButton(title: String, modifier: Modifier, click: () -> Unit) =
    Surface(click, modifier.heightIn(min = 48.dp), shape = RoundedCornerShape(15.dp), color = Color(0xFF202B27)) { Box(contentAlignment = Alignment.Center) { Text(title, color = Color.White, fontSize = 15.sp) } }

/** The wrong questions' numbers in red boxes; which of them were left blank or marked twice is said under them. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WrongNumbers(list: List<PaperScan.Wrong>) {
    if (list.isEmpty()) { Text(tr("✓ كل الإجابات صحيحة", "✓ Every answer is right"), color = Color(0xFF7FDCB8), fontWeight = FontWeight.Bold); return }
    Text(tr("الأسئلة الخاطئة", "Wrong answers"), color = Color.White, fontSize = 15.sp)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
        list.forEach { w -> Box(Modifier.size(40.dp, 32.dp).background(Color(0xFFC8372D), RoundedCornerShape(9.dp)), contentAlignment = Alignment.Center) { Text("${w.number}", color = Color.White, fontWeight = FontWeight.Bold) } }
    }
    for ((kind, title) in listOf(PaperScan.Fault.BLANK to tr("بلا إجابة", "Blank"), PaperScan.Fault.DOUBLE to tr("أكثر من إجابة", "More than one answer"))) {
        val some = list.filter { it.kind == kind }
        if (some.isNotEmpty()) Text("$title: " + some.joinToString(tr("، ", ", ")) { "${it.number}" }, color = Color.White.copy(alpha = .75f), fontSize = 13.sp)
    }
}
