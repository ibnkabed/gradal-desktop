package com.ibnkabed.gradalscan

import android.graphics.Bitmap
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

private val gap = Arrangement.spacedBy(10.dp)
private val edges = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 24.dp)
private fun List<Double>.shownAverage() = if (isEmpty()) "—" else "${Math.round(average())}%"

// tests

@Composable
fun TestsScreen(store: Store, nav: Nav) {
    var search by remember { mutableStateOf("") }
    Page(tr("الاختبارات", "Tests"), bottom = { if (store.quizzes.isNotEmpty()) ScanButton(nav) }) { pad ->
        if (store.quizzes.isEmpty()) {
            Box(Modifier.padding(pad)) {
                if (store.linked) Empty(Icons.Filled.Checklist, tr("لا اختبارات بعد", "No tests yet"), tr("أعدّ اختبارك في Gradal Desktop، فيظهر هنا وحده.", "Make your test in Gradal Desktop; it appears here by itself."),
                    if (store.syncing) tr("يزامن الآن…", "Syncing…") else tr("مزامنة", "Sync")) { store.syncNow() }
                else Empty(Icons.Filled.Computer, tr("اربط كمبيوترك أولًا", "Link your computer first"),
                    tr("تُعدّ الاختبارات في Gradal Desktop على Windows أو Mac، وتُصحَّح هنا بالكاميرا.", "Tests are made in Gradal Desktop on Windows or Mac, and graded here with the camera."),
                    tr("ربط الكمبيوتر", "Link the computer")) { nav.tab = 2 }
            }
            return@Page
        }
        Refresh(store, Modifier.padding(pad)) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = edges, verticalArrangement = gap) {
                item { Search(search, { search = it }, tr("بحث", "Search")) }
                if (store.syncProblem != null && store.waiting > 0) item {
                    Line { Icon(Icons.Filled.WifiOff, null, tint = warn); Text(tr("${papersWord(store.waiting)} بانتظار الكمبيوتر، ومحفوظة في الجوال.", "${papersWord(store.waiting)} waiting for the computer, safe on this phone."), color = warn) }
                }
                items(store.quizzes.filter { it.name.contains(search.trim(), true) }, { it.id }) { quiz ->
                    val classes = store.classes(quiz); val total = classes.sumOf { store.students(it).size }; val done = store.countedScans(quiz).size
                    Panel {
                        Line(click = { nav.open(Screen.Test(quiz.id)) }) {
                            Column(Modifier.weight(1f), Arrangement.spacedBy(3.dp)) {
                                Text(quiz.name, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                                Text(listOf(classes.joinToString(tr("، ", ", ")) { it.name }, quiz.date, questionsWord(quiz.questionCount)).filter { it.isNotEmpty() }.joinToString(" · "), color = soft, fontSize = 14.sp)
                            }
                            if (done > 0) Text(ratio("$done", "${maxOf(total, done)}"), Modifier.background(MaterialTheme.colorScheme.primaryContainer, CircleShape).padding(horizontal = 12.dp, vertical = 5.dp),
                                MaterialTheme.colorScheme.onPrimaryContainer, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }
}

/** One test: its numbers, every student's grade, and the way to its grade record. */
@Composable
fun TestScreen(store: Store, nav: Nav, id: String) {
    val quiz = store.quiz(id) ?: return Gone(nav)
    var classId by remember { mutableStateOf("") }
    val papers = store.countedScans(quiz); val classes = store.classes(quiz)
    val by = papers.filter { it.studentId != null }.associateBy { it.studentId }
    val listed = classes.flatMap { store.students(it) }.map { it.id }.toSet()
    val strangers = papers.filter { it.studentId !in listed }
    val percents = papers.map { percentOf(Grading.grade(quiz, it.answers)) }
    Page(quiz.name, nav::back, bottom = { Box(Modifier.navigationBarsPadding()) { ScanButton(nav) } }) { pad ->
        Refresh(store, Modifier.padding(pad)) {
            LazyColumn(Modifier.fillMaxSize().testTag("grades"), contentPadding = edges, verticalArrangement = gap) {
                item {
                    Panel {
                        Row(Modifier.padding(vertical = 10.dp)) {
                            Stat("${papers.size}", tr("الأوراق", "Papers")); Stat(percents.shownAverage(), tr("المتوسط", "Average"))
                            Stat(percents.maxOrNull()?.let { "${Math.round(it)}%" } ?: "—", tr("الأعلى", "Highest")); Stat(percents.minOrNull()?.let { "${Math.round(it)}%" } ?: "—", tr("الأدنى", "Lowest"))
                        }
                        HorizontalDivider()
                        Line(Modifier.testTag("record"), { nav.open(Screen.TestRecord(id)) }) {
                            Icon(Icons.Filled.TableChart, null, tint = MaterialTheme.colorScheme.primary); Text(tr("سجل الدرجات", "Grade record"), Modifier.weight(1f), fontWeight = FontWeight.Bold)
                        }
                    }
                }
                if (strangers.isNotEmpty()) item {
                    Caption(tr("بلا طالب معروف: اضغط لتختاره", "No known student: tap to choose"))
                    Panel { strangers.forEach { PaperLine(store.displayName(it), it, quiz) { nav.open(Screen.Paper(it)) } } }
                }
                if (classes.size > 1) item {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilterChip(classId.isEmpty(), { classId = "" }, { Text(tr("كل الفصول", "All classes")) })
                        classes.take(4).forEach { c -> FilterChip(classId == c.id, { classId = c.id }, { Text(c.name) }) }
                    }
                }
                items(classes.filter { classId.isEmpty() || it.id == classId }, { it.id }) { cls ->
                    Caption(cls.name)
                    Panel {
                        store.students(cls).forEach { st ->
                            val scan = by[st.id]
                            if (scan != null) PaperLine(st.name, scan, quiz) { nav.open(Screen.Paper(scan)) }
                            else Line(click = { nav.open(Screen.Paper(store.newScan(quiz, st))) }) { Text(st.name, Modifier.weight(1f)); Text(tr("لم تُصحح", "Not graded"), color = soft, fontSize = 14.sp) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun RowScope.Stat(value: String, label: String) = Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
    Text(value, fontSize = 21.sp, fontWeight = FontWeight.Bold); Text(label, color = soft, fontSize = 12.sp)
}

@Composable
private fun PaperLine(name: String, scan: Scan, quiz: Quiz, click: () -> Unit) = Line(click = click) {
    Row(Modifier.weight(1f), Arrangement.spacedBy(6.dp), Alignment.CenterVertically) {
        Text(name)
        if (scan.waiting) Icon(Icons.Filled.Schedule, tr("بانتظار الكمبيوتر", "Waiting for the computer"), Modifier.size(16.dp), warn)
    }
    GradeText(Grading.grade(quiz, scan.answers))
}

// one paper

/** Its picture with the marks, whose it is, and every answer. Nothing changes until «Save». */
@Composable
fun PaperScreen(store: Store, nav: Nav, first: Scan) {
    val quiz = store.quiz(first.quizId) ?: return Gone(nav)
    val isNew = store.scan(first.id) == null
    var scan by remember { mutableStateOf(first) }
    var image by remember { mutableStateOf<Bitmap?>(null) }
    var choosing by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var leaving by remember { mutableStateOf(false) }
    var zoom by remember { mutableStateOf(false) }
    val changed = scan != first
    val leave = { if (changed) leaving = true else nav.back() }
    BackHandler { leave() }
    LaunchedEffect(scan) {
        if (scan.hasImage) store.fetchImage(scan.id)
        if (store.imageFile(scan.id).exists()) image = withContext(Dispatchers.Default) { GradedPage.image(store.gradedPage(scan, quiz), store.bubbleRadius) }
    }
    Page(tr("الورقة", "Paper"), leave, { TextButton({ store.saveScan(scan); nav.back() }, Modifier.testTag("save"), changed) { Text(tr("حفظ", "Save"), fontSize = 17.sp, fontWeight = FontWeight.Bold) } }) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize().testTag("paper"), contentPadding = edges, verticalArrangement = gap) {
            item {
                Panel {
                    Line {
                        Column(Modifier.weight(1f)) { Text(store.displayName(scan), fontSize = 18.sp, fontWeight = FontWeight.Bold); Text(quiz.name, color = soft, fontSize = 14.sp) }
                        GradeText(Grading.grade(quiz, scan.answers), Modifier.testTag("grade"), true)
                    }
                    HorizontalDivider()
                    Line(Modifier.testTag("student"), { choosing = true }) { Text(tr("الطالب", "Student"), Modifier.weight(1f)); Text(tr("تغيير", "Change"), color = MaterialTheme.colorScheme.primary) }
                }
            }
            image?.let { bmp -> item { Panel { Image(bmp.asImageBitmap(), tr("الورقة", "Paper"), Modifier.fillMaxWidth().heightIn(max = 380.dp).clickable { zoom = true }, contentScale = ContentScale.Fit) } } }
            item { Caption(tr("الإجابات (الصحيحة بإطار أخضر)", "Answers (the right one has a green ring)")) }
            item {
                Panel {
                    repeat(quiz.questionCount) { i ->
                        Answer(i, quiz, scan.answers.getOrElse(i) { "" }) { a -> scan = scan.copy(answers = List(quiz.questionCount) { if (it == i) a else scan.answers.getOrElse(it) { "" } }) }
                    }
                }
            }
            if (!isNew) item {
                TextButton({ deleting = true }, Modifier.fillMaxWidth()) { Text(tr("حذف الورقة", "Delete the paper"), color = bad) }
            }
        }
    }
    if (choosing) StudentPicker(store, quiz, { choosing = false }) { scan = scan.copy(studentId = it); choosing = false }
    if (deleting) Confirm(tr("حذف هذه الورقة؟ تُحذف من الكمبيوتر أيضًا.", "Delete this paper? It is deleted on the computer too."), tr("حذف", "Delete"), { deleting = false }) { store.deleteScan(scan.id); nav.back() }
    if (leaving) Confirm(tr("الخروج بلا حفظ التعديل؟", "Leave without saving the change?"), tr("خروج", "Leave"), { leaving = false }) { nav.back() }
    if (zoom) image?.let { Zoom(it) { zoom = false } }
}

@Composable
private fun Answer(i: Int, quiz: Quiz, answer: String, change: (String) -> Unit) {
    val key = quiz.key.getOrElse(i) { "" }
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 5.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        Text("${i + 1}", Modifier.width(28.dp), soft, textAlign = TextAlign.Center)
        CompositionLocalProvider(LocalLayoutDirection provides if (quiz.isArabic) LayoutDirection.Rtl else LayoutDirection.Ltr) {
            Row(Modifier.weight(1f), Arrangement.spacedBy(9.dp)) {
                Grading.letters.take(quiz.bubbles.getOrNull(i)?.size ?: 4).forEach { letter ->
                    val on = letter in answer
                    Surface({ change(if (on) answer.replace(letter, "") else Grading.letters.filter { it in answer || it == letter }.joinToString("")) }, Modifier.size(42.dp).testTag("q${i + 1}$letter"),
                        shape = CircleShape, color = if (on) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurface.copy(alpha = .09f),
                        contentColor = if (on) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.onSurface, border = if (letter in key) BorderStroke(3.dp, good) else null) {
                        Box(contentAlignment = Alignment.Center) { Text(Grading.display(letter, quiz.language), fontWeight = FontWeight.Bold) }
                    }
                }
            }
        }
        if (key.isEmpty()) Text(tr("لا يُحتسب", "Not counted"), color = soft, fontSize = 12.sp)
        else if (Grading.isCorrect(answer, key)) Icon(Icons.Filled.CheckCircle, tr("صحيحة", "Right"), tint = good) else Icon(Icons.Filled.Cancel, tr("خاطئة", "Wrong"), tint = bad)
    }
}

@Composable
private fun StudentPicker(store: Store, quiz: Quiz, close: () -> Unit, choose: (String?) -> Unit) {
    var search by remember { mutableStateOf("") }
    Dialog(close) {
        Surface(shape = RoundedCornerShape(24.dp), color = MaterialTheme.colorScheme.surface) {
            Column(Modifier.padding(16.dp).heightIn(max = 560.dp), Arrangement.spacedBy(8.dp)) {
                Search(search, { search = it }, tr("بحث باسم الطالب أو رقمه", "Search by name or number"))
                LazyColumn {
                    item { Line(click = { choose(null) }) { Text(tr("غير محدد", "Not set"), color = soft) } }
                    items(store.studentsFor(quiz).filter { it.name.contains(search.trim(), true) || it.gradalId == search.trim() }, { it.id }) { s ->
                        Line(click = { choose(s.id) }) { Text(s.name, Modifier.weight(1f)); Text(s.gradalId, color = soft) }
                    }
                }
            }
        }
    }
}

@Composable
fun Confirm(text: String, action: String, close: () -> Unit, run: () -> Unit) = AlertDialog(close, { TextButton({ close(); run() }, Modifier.testTag("confirm")) { Text(action, color = bad, fontWeight = FontWeight.Bold) } },
    dismissButton = { TextButton(close) { Text(tr("إلغاء", "Cancel")) } }, text = { Text(text, fontSize = 17.sp) })

@Composable
private fun Zoom(bmp: Bitmap, close: () -> Unit) = Dialog(close, DialogProperties(usePlatformDefaultWidth = false)) {
    var scale by remember { mutableFloatStateOf(1f) }; var move by remember { mutableStateOf(Offset.Zero) }
    Box(Modifier.fillMaxSize().background(Color.Black).pointerInput(Unit) {
        detectTransformGestures { _, pan, zoom, _ -> scale = (scale * zoom).coerceIn(1f, 6f); move = if (scale == 1f) Offset.Zero else move + pan }
    }) {
        Image(bmp.asImageBitmap(), null, Modifier.fillMaxSize().graphicsLayer(scaleX = scale, scaleY = scale, translationX = move.x, translationY = move.y), contentScale = ContentScale.Fit)
        IconButton(close, Modifier.statusBarsPadding().padding(8.dp).background(Color.Black.copy(alpha = .6f), CircleShape)) { Icon(Icons.Filled.Close, tr("إغلاق", "Close"), tint = Color.White) }
    }
}

// the grade record

/** The record as it will be printed, and the phone's own ways to send, save and print it. */
@Composable
fun RecordScreen(store: Store, nav: Nav, name: String, kinds: List<RecordKind>, table: (RecordKind) -> GradeTable, papers: (() -> ByteArray)?) {
    val context = LocalContext.current; val scope = rememberCoroutineScope()
    var kind by remember { mutableStateOf(RecordKind.TOTAL) }
    var pages by remember { mutableStateOf<List<Bitmap>>(emptyList()) }
    var menu by remember { mutableStateOf(false) }
    val fileName = "$name - ${tr("سجل الدرجات", "Grade record")}" + if (kinds.isEmpty()) "" else " - ${kind.title}"
    fun send(ext: String, mime: String, title: String = fileName, make: () -> ByteArray) { scope.launch { share(context, withContext(Dispatchers.Default) { store.outFile(title, ext, make()) }, mime) } }
    LaunchedEffect(kind, store.db.rev) { pages = withContext(Dispatchers.Default) { render(context.cacheDir, table(kind).pdf()) } }
    Page(tr("سجل الدرجات", "Grade record"), nav::back, {
        if (papers != null) {
            IconButton({ menu = true }) { Icon(Icons.Filled.MoreVert, tr("المزيد", "More")) }
            DropdownMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text(tr("إرسال الأوراق المصححة PDF", "Send the graded papers as PDF")) }, { menu = false; send("pdf", "application/pdf", "$name - ${tr("الأوراق المصححة", "Graded papers")}", papers) })
            }
        }
    }, {
        Surface(color = MaterialTheme.colorScheme.surfaceContainer, shadowElevation = 6.dp) {
            Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(12.dp), Arrangement.spacedBy(10.dp)) {
                Act(tr("إرسال PDF", "Send PDF"), Icons.Filled.Share, "sendPDF") { send("pdf", "application/pdf") { table(kind).pdf() } }
                Act("Excel", Icons.Filled.TableChart, "sendExcel") { send("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet") { table(kind).workbook() } }
                Act(tr("طباعة", "Print"), Icons.Filled.Print, "print") { scope.launch { Printing.printPdf(context, withContext(Dispatchers.Default) { store.outFile(fileName, "pdf", table(kind).pdf()) }, name) } }
            }
        }
    }) { pad ->
        Column(Modifier.padding(pad)) {
            if (kinds.isNotEmpty()) SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)) {
                kinds.forEachIndexed { i, k -> SegmentedButton(kind == k, { kind = k }, SegmentedButtonDefaults.itemShape(i, kinds.size), Modifier.testTag("kind${k.name}")) { Text(k.title) } }
            }
            LazyColumn(Modifier.fillMaxSize().testTag("preview"), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                items(pages) { Image(it.asImageBitmap(), null, Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(Color.White), contentScale = ContentScale.FillWidth) }
            }
        }
    }
}

@Composable
private fun RowScope.Act(title: String, icon: ImageVector, tag: String, click: () -> Unit) = FilledTonalButton(click, Modifier.weight(1f).testTag(tag), shape = RoundedCornerShape(14.dp), contentPadding = PaddingValues(6.dp)) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) { Icon(icon, null); Text(title, fontWeight = FontWeight.Bold, maxLines = 1) }
}

private fun render(folder: File, pdf: ByteArray): List<Bitmap> {
    val file = File.createTempFile("record", ".pdf", folder)
    try {
        file.writeBytes(pdf)
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { fd ->
            PdfRenderer(fd).use { doc ->
                return (0 until minOf(doc.pageCount, 24)).map { i ->
                    doc.openPage(i).use { p -> Bitmap.createBitmap(1240, 1240 * p.height / p.width, Bitmap.Config.ARGB_8888).also { it.eraseColor(android.graphics.Color.WHITE); p.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY) } }
                }
            }
        }
    } finally { file.delete() }
}

// students

@Composable
fun StudentsScreen(store: Store, nav: Nav) {
    var search by remember { mutableStateOf("") }
    Page(tr("الطلاب", "Students")) { pad ->
        if (store.classes.isEmpty()) { Box(Modifier.padding(pad)) { Empty(Icons.Filled.Groups, tr("لا فصول بعد", "No classes yet"), tr("تأتي الفصول وأسماء الطلاب من الكمبيوتر.", "Classes and students come from the computer.")) }; return@Page }
        Refresh(store, Modifier.padding(pad)) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = edges, verticalArrangement = gap) {
                item { Search(search, { search = it }, tr("بحث باسم الطالب أو رقمه", "Search by name or number")) }
                items(store.classes, { it.id }) { cls ->
                    val all = store.students(cls); val q = search.trim(); val found = all.filter { it.name.contains(q, true) || it.gradalId == q }
                    if (found.isNotEmpty()) {
                        Caption("${cls.name} · ${studentsWord(all.size)}")
                        Panel {
                            if (q.isEmpty()) {
                                Line(Modifier.testTag("classRecord"), { nav.open(Screen.ClassRecord(cls.id)) }) {
                                    Icon(Icons.Filled.TableChart, null, tint = MaterialTheme.colorScheme.primary); Text(tr("سجل درجات الفصل", "The class's grade record"), fontWeight = FontWeight.Bold)
                                }
                                HorizontalDivider()
                            }
                            found.forEach { s -> Line(click = { nav.open(Screen.Pupil(s.id)) }) { Text(s.name, Modifier.weight(1f)); Text(s.gradalId, color = soft) } }
                        }
                    }
                }
            }
        }
    }
}

/** One student in every test. */
@Composable
fun StudentScreen(store: Store, nav: Nav, student: Student) {
    val rows = store.quizzes.mapNotNull { q -> store.countedScans(q).firstOrNull { it.studentId == student.id }?.let { q to it } }
    Page(student.name, nav::back) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = edges, verticalArrangement = gap) {
            item {
                Panel {
                    Fact(tr("الفصل", "Class"), student.classIds.joinToString(tr("، ", ", ")) { store.className(it) })
                    Fact(tr("رقمه في الورقة", "Number on the sheet"), student.gradalId)
                    Fact(tr("المتوسط", "Average"), rows.map { (q, s) -> percentOf(Grading.grade(q, s.answers)) }.shownAverage())
                }
            }
            item { Caption(tr("الاختبارات", "Tests")) }
            item {
                Panel {
                    if (rows.isEmpty()) Line { Text(tr("لا أوراق بعد", "No papers yet"), color = soft) }
                    rows.forEach { (q, s) -> Line(click = { nav.open(Screen.Paper(s)) }) { Column(Modifier.weight(1f)) { Text(q.name); Text(q.date, color = soft, fontSize = 13.sp) }; GradeText(Grading.grade(q, s.answers)) } }
                }
            }
        }
    }
}

@Composable
fun Fact(name: String, value: String, modifier: Modifier = Modifier) = Line(modifier) { Text(name, Modifier.weight(1f)); Text(value, color = soft, textAlign = TextAlign.End) }
