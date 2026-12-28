package com.ibnkabed.gradalscan

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.AudioManager
import android.media.ToneGenerator
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.provider.MediaStore
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BinaryBitmap
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.Executors

/** What the camera saw in one frame. */
sealed interface ScanEvent {
    data object Nothing : ScanEvent
    data class Seen(val corners: List<Pt>, val w: Int, val h: Int, val holding: Boolean) : ScanEvent
    data class Blocked(val code: Int, val known: Boolean, val corners: List<Pt>, val w: Int, val h: Int) : ScanEvent
    data class Accepted(val read: SheetRead, val jpeg: ByteArray?, val corners: List<Pt>, val w: Int, val h: Int) : ScanEvent
}

/**
 * The camera's luma plane -> SheetReader, frames dropped while one is being read:
 * a paper is accepted when two consecutive reads agree; then nothing more until the markers are gone for 0.7 s or a
 * different paper shows up. The answers come from the frame; the review copy from a full-resolution still taken right then.
 */
class SheetAnalyzer(private val layouts: SheetLayouts, private val grids: () -> Map<Int, Pair<Int, List<List<List<Double>>>?>>,
                    private val still: ((GrayImage?) -> Unit) -> Unit, private val onEvent: (ScanEvent) -> Unit) : ImageAnalysis.Analyzer {
    private var previousKey: String? = null
    private var locked = false
    private var lockedId = ""
    private var lastSeen = 0L
    @Volatile private var pending = false

    override fun analyze(image: ImageProxy) {
        try { frame(luma(image)) } finally { image.close() }
    }

    private fun frame(gray: GrayImage) {
        val now = SystemClock.elapsedRealtime()
        val located = SheetReader.locate(gray, layouts)
        if (located == null) {
            previousKey = null
            if (locked && now - lastSeen > 700) locked = false
            onEvent(ScanEvent.Nothing); return
        }
        lastSeen = now
        if (pending) return
        val grid = grids()[located.code]
        val bubbles = grid?.second
        if (grid == null || bubbles == null || bubbles.size < grid.first) {
            previousKey = null
            onEvent(ScanEvent.Blocked(located.code, grid != null, located.corners, gray.width, gray.height)); return
        }
        val read = SheetReader.readBubbles(gray, layouts, located, grid.first, bubbles)
        val paperId = "${read.quizCode}/${read.studentId}"
        if (locked) {
            if (paperId == lockedId) { onEvent(ScanEvent.Seen(located.corners, gray.width, gray.height, true)); return }
            locked = false
        }
        val key = paperId + "|" + read.version + "|" + read.answers.joinToString(",")
        if (key == previousKey) {
            previousKey = null; locked = true; lockedId = paperId; pending = true
            still { photo ->
                onEvent(ScanEvent.Accepted(read, GrayJpeg.encode(review(photo, gray, read, layouts)), located.corners, gray.width, gray.height))
                pending = false
            }
        } else {
            previousKey = key
            onEvent(ScanEvent.Seen(located.corners, gray.width, gray.height, false))
        }
    }

    companion object {
        fun luma(image: ImageProxy): GrayImage {
            val plane = image.planes[0]
            val w = image.width; val h = image.height
            val buf = plane.buffer; val row = plane.rowStride
            val px = ByteArray(w * h)
            for (y in 0 until h) { buf.position(y * row); buf.get(px, y * w, w) }
            return rotate(GrayImage(w, h, px), image.imageInfo.rotationDegrees)
        }

        /** The accepted paper's review copy: from the still when it shows the same paper, else from the frame. */
        fun review(photo: GrayImage?, frame: GrayImage, read: SheetRead, layouts: SheetLayouts): GrayImage {
            val at = photo?.let { SheetReader.locate(it, layouts) }?.takeIf { it.code == read.quizCode && it.version == read.version }
            return if (at != null) ReviewImage.warp(photo, at.h, layouts.pageWidthMm, layouts.pageHeightMm)
                else ReviewImage.warp(frame, read.homography, layouts.pageWidthMm, layouts.pageHeightMm)
        }

        /** The frame turned upright, so the reader sees what the screen shows. */
        fun rotate(g: GrayImage, degrees: Int): GrayImage {
            if (degrees % 360 == 0) return g
            val w = g.width; val h = g.height
            return when (degrees % 360) {
                90 -> GrayImage(h, w, ByteArray(w * h).also { o -> for (y in 0 until h) for (x in 0 until w) o[x * h + (h - 1 - y)] = g.pixels[y * w + x] })
                180 -> GrayImage(w, h, ByteArray(w * h) { g.pixels[w * h - 1 - it] })
                else -> GrayImage(h, w, ByteArray(w * h).also { o -> for (y in 0 until h) for (x in 0 until w) o[(w - 1 - x) * h + y] = g.pixels[y * w + x] })
            }
        }
    }
}

/** Reads a sheet from a picture the teacher already took, with the same reader as the camera. */
object PhotoReader {
    sealed interface Outcome { class Read(val read: SheetRead, val jpeg: ByteArray) : Outcome; class Unknown(val code: Int) : Outcome; data object Nothing : Outcome }

    fun open(context: Context, uri: Uri): Bitmap? = runCatching {
        if (Build.VERSION.SDK_INT >= 28) ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, uri)) { d, info, _ ->      // turned upright by the decoder
            d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val long = maxOf(info.size.width, info.size.height)
            if (long > 3000) d.setTargetSize(info.size.width * 3000 / long, info.size.height * 3000 / long)
        } else @Suppress("DEPRECATION") MediaStore.Images.Media.getBitmap(context.contentResolver, uri)
    }.getOrNull()

    fun read(picture: Bitmap, layouts: SheetLayouts, grids: Map<Int, Pair<Int, List<List<List<Double>>>?>>): Outcome {
        val gray = GrayJpeg.gray(picture)
        val found = SheetReader.locate(gray, layouts) ?: return Outcome.Nothing
        val grid = grids[found.code]; val bubbles = grid?.second ?: return Outcome.Unknown(found.code)
        val read = SheetReader.readBubbles(gray, layouts, found, grid.first, bubbles)
        return Outcome.Read(read, GrayJpeg.encode(ReviewImage.warp(gray, found.h, layouts.pageWidthMm, layouts.pageHeightMm)))
    }
}

/** Finds the computer's link code in the camera's picture, on the phone itself. */
class CodeAnalyzer(private val found: (String) -> Unit) : ImageAnalysis.Analyzer {
    private var done = false

    companion object {
        fun decode(luma: ByteArray, stride: Int, w: Int, h: Int): String? =
            runCatching { QRCodeReader().decode(BinaryBitmap(HybridBinarizer(PlanarYUVLuminanceSource(luma, stride, h, 0, 0, w, h, false)))).text }.getOrNull()
    }

    override fun analyze(image: ImageProxy) {
        image.use {
            if (done) return
            val plane = it.planes[0]; val data = ByteArray(plane.buffer.remaining()).also { b -> plane.buffer.get(b) }
            if (data.size < plane.rowStride * (it.height - 1) + it.width) return
            val full = if (data.size >= plane.rowStride * it.height) data else data.copyOf(plane.rowStride * it.height)
            val text = decode(full, plane.rowStride, it.width, it.height)
            if (text != null && text.startsWith("gradal://link")) { done = true; found(text) }
        }
    }
}

/** The camera's permission, asked once; `denied` after a refusal. */
class CameraPermission(val granted: Boolean, val denied: Boolean)

@Composable
fun cameraPermission(): CameraPermission {
    val context = LocalContext.current
    var granted by remember { mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }
    var denied by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted = it; denied = !it }
    LaunchedEffect(Unit) { if (!granted) ask.launch(Manifest.permission.CAMERA) }
    return CameraPermission(granted, denied)
}

@Composable
fun Denied(modifier: Modifier) {
    val context = LocalContext.current
    Column(modifier.padding(24.dp).background(MaterialTheme.colorScheme.surface, RoundedCornerShape(18.dp)).padding(24.dp), Arrangement.spacedBy(12.dp), Alignment.CenterHorizontally) {
        Text(tr("الكاميرا غير مسموحة", "The camera is not allowed"), fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(tr("اسمح لتطبيق Gradal Scan بالكاميرا من الإعدادات، ثم ارجع.", "Allow the camera for Gradal Scan in Settings, then come back."), textAlign = TextAlign.Center)
        Button({ context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))) }) { Text(tr("فتح الإعدادات", "Open Settings")) }
    }
}

@Composable
fun RoundButton(icon: ImageVector, name: String, tag: String = "", click: () -> Unit) =
    IconButton(click, Modifier.size(48.dp).background(Color.Black.copy(alpha = .6f), CircleShape).testTag(tag)) { Icon(icon, name, tint = Color.White) }

/** The camera over the whole screen; `prepare` gets the still camera when `photos` is wanted and returns what reads the frames. */
@Composable
fun CameraView(photos: Boolean, ready: (Camera) -> Unit = {}, prepare: (ImageCapture?, java.util.concurrent.ExecutorService) -> ImageAnalysis.Analyzer) {
    val owner = LocalLifecycleOwner.current
    val executor = remember { Executors.newSingleThreadExecutor() }
    var provider by remember { mutableStateOf<ProcessCameraProvider?>(null) }
    DisposableEffect(Unit) { onDispose { provider?.unbindAll(); executor.shutdown() } }
    AndroidView({ ctx ->
        val view = PreviewView(ctx).apply { scaleType = PreviewView.ScaleType.FIT_CENTER; implementationMode = PreviewView.ImplementationMode.COMPATIBLE }
        val future = ProcessCameraProvider.getInstance(ctx)
        future.addListener({
            runCatching {                                                 // a tablet with no back camera still reads chosen pictures
                val p = future.get(); provider = p
                val preview = Preview.Builder().build().also { it.surfaceProvider = view.surfaceProvider }
                val capture = if (photos) ImageCapture.Builder().setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY).build() else null
                @Suppress("DEPRECATION")
                val analysis = ImageAnalysis.Builder().setTargetResolution(android.util.Size(1080, 1920)).setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
                analysis.setAnalyzer(executor, prepare(capture, executor))
                p.unbindAll()
                ready(p.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, *listOfNotNull(preview, analysis, capture).toTypedArray()))
            }
        }, ContextCompat.getMainExecutor(ctx))
        view
    }, Modifier.fillMaxSize())
}

/** A full-resolution still, upright and gray; null when the camera gives none. */
fun takeStill(capture: ImageCapture?, executor: java.util.concurrent.ExecutorService, done: (GrayImage?) -> Unit) {
    if (capture == null) return done(null)
    if (executor.isShutdown) return
    capture.takePicture(executor, object : ImageCapture.OnImageCapturedCallback() {
        override fun onCaptureSuccess(image: ImageProxy) {
            val bytes = runCatching { val b = image.planes[0].buffer; ByteArray(b.remaining()).also { b.get(it) } }.getOrNull()
            val rotation = image.imageInfo.rotationDegrees
            image.close()
            done(bytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }?.let { SheetAnalyzer.rotate(GrayJpeg.gray(it), rotation) })
        }
        override fun onError(exception: ImageCaptureException) = done(null)
    })
}

/** The sheet's outline over the picture (the frame is fitted like the preview). */
@Composable
fun Outline(corners: List<Pt>, w: Int, h: Int) = Canvas(Modifier.fillMaxSize()) {
    val s = minOf(size.width / w, size.height / h)
    val ox = (size.width - w * s) / 2; val oy = (size.height - h * s) / 2
    val path = Path().apply { corners.forEachIndexed { i, p -> val x = (ox + p.x * s).toFloat(); val y = (oy + p.y * s).toFloat(); if (i == 0) moveTo(x, y) else lineTo(x, y) }; close() }
    drawPath(path, Color(0xFF1F9A6E), style = Stroke(width = 6f))
}

@Composable
fun CodeScanner(close: () -> Unit, found: (String) -> Unit) {
    val main = ContextCompat.getMainExecutor(LocalContext.current)
    val permission = cameraPermission()
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (permission.granted) CameraView(false) { _, _ -> CodeAnalyzer { text -> main.execute { found(text) } } }
        if (permission.denied) Denied(Modifier.align(Alignment.Center))
        Box(Modifier.statusBarsPadding().padding(12.dp)) { RoundButton(Icons.Filled.Close, tr("إغلاق", "Close"), click = close) }
        Text(tr("وجّه الكاميرا إلى المربع الظاهر في شاشة الكمبيوتر", "Point the camera at the square on the computer's screen"),
            Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(28.dp).background(Color.Black.copy(alpha = .7f), RoundedCornerShape(16.dp)).padding(16.dp), Color.White, fontSize = 17.sp, textAlign = TextAlign.Center)
    }
}

/** Grades any Gradal sheet: the test comes from its barcode, the student from his number. */
@Composable
fun ScannerScreen(store: Store, nav: Nav) {
    val context = LocalContext.current; val scope = rememberCoroutineScope(); val view = LocalView.current
    val permission = cameraPermission()
    val aim = tr("وجّه الكاميرا إلى الورقة كاملة. تُصحَّح وتُحفظ وحدها.", "Point the camera at the whole sheet. It is graded and saved by itself.")
    val next = tr("حُفظت. ضع الورقة التالية.", "Saved. Place the next paper.")
    var status by remember { mutableStateOf(aim) }
    var outline by remember { mutableStateOf<Triple<List<Pt>, Int, Int>?>(null) }
    var torch by remember { mutableStateOf(false) }
    var still by remember { mutableStateOf<Bitmap?>(null) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    val beep = remember { runCatching { ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80) }.getOrNull() }
    DisposableEffect(Unit) { view.keepScreenOn = true; onDispose { view.keepScreenOn = false; beep?.release() } }
    fun unknown(code: Int) = if (store.quizzes.any { q -> q.paperSheets.any { it.code == code } }) tr("هذه ورقة أسئلة. اخرج واختر «ورقة الأسئلة» ثم الطالب.", "This is a question paper. Go back and choose “Question paper”, then the student.")
        else tr("اختبار هذه الورقة ($code) ليس في الجوال. زامن مع الكمبيوتر.", "This paper's test ($code) is not on the phone. Sync with the computer.")
    fun accept(read: SheetRead, jpeg: ByteArray?) {
        val made = store.addScan(read, jpeg)
        if (made == null) { status = unknown(read.quizCode); return }
        nav.card = made; nav.count++; status = next
        beep?.startTone(ToneGenerator.TONE_PROP_ACK, 150)
    }
    fun read(uri: Uri) = scope.launch {
        val grids = store.scanGrids
        val picture = withContext(Dispatchers.IO) { PhotoReader.open(context, uri) }
        still = picture
        when (val o = picture?.let { withContext(Dispatchers.Default) { PhotoReader.read(it, store.layout, grids) } } ?: PhotoReader.Outcome.Nothing) {
            is PhotoReader.Outcome.Read -> accept(o.read, o.jpeg)
            is PhotoReader.Outcome.Unknown -> status = unknown(o.code)
            PhotoReader.Outcome.Nothing -> status = tr("لم أجد ورقة إجابة في الصورة. صوّر الورقة كاملة بزواياها الأربع.", "No answer sheet in this picture. Take the whole sheet with its four corners.")
        }
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> uri?.let(::read) }
    LaunchedEffect(Unit) { (context as? MainActivity)?.testPicture?.let { if (nav.count == 0) read(Uri.fromFile(java.io.File(it))) } }

    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (permission.granted) {
            val main = ContextCompat.getMainExecutor(context)
            CameraView(true, { camera = it }) { capture, executor ->
                SheetAnalyzer(store.layout, { store.scanGrids }, { done ->
                    takeStill(capture, executor, done)
                }) { event ->
                    main.execute {
                        when (event) {
                            ScanEvent.Nothing -> { outline = null; if (still == null) status = if (nav.card == null) aim else tr("ضع الورقة التالية", "Place the next paper") }
                            is ScanEvent.Blocked -> { still = null; outline = Triple(event.corners, event.w, event.h); status = unknown(event.code) }
                            is ScanEvent.Seen -> { still = null; outline = Triple(event.corners, event.w, event.h); status = if (event.holding) next else tr("ثبّت الجوال…", "Hold still…") }
                            is ScanEvent.Accepted -> { outline = Triple(event.corners, event.w, event.h); accept(event.read, event.jpeg) }
                        }
                    }
                }
            }
            outline?.let { Outline(it.first, it.second, it.third) }
        }
        still?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize().background(Color.Black).padding(vertical = 70.dp)) }
        if (permission.denied && still == null) Denied(Modifier.align(Alignment.Center))

        Row(Modifier.fillMaxWidth().statusBarsPadding().padding(12.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            RoundButton(Icons.Filled.Close, tr("إغلاق", "Close"), "closeScanner") { nav.back() }
            Box(Modifier.weight(1f), Alignment.Center) { if (nav.count > 0) Text(papersWord(nav.count), Modifier.background(Color.Black.copy(alpha = .6f), CircleShape).padding(horizontal = 16.dp, vertical = 8.dp), Color.White, fontWeight = FontWeight.Bold) }
            RoundButton(Icons.Filled.Photo, tr("من صورة", "From a picture"), "picture") { pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }
            RoundButton(if (torch) Icons.Filled.FlashlightOn else Icons.Filled.FlashlightOff, tr("الإضاءة", "Light")) { torch = !torch; camera?.cameraControl?.enableTorch(torch) }
        }
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().navigationBarsPadding().padding(14.dp), Arrangement.spacedBy(12.dp), Alignment.CenterHorizontally) {
            Text(status, Modifier.background(Color.Black.copy(alpha = .7f), RoundedCornerShape(18.dp)).padding(horizontal = 18.dp, vertical = 11.dp), Color.White, fontSize = 17.sp, textAlign = TextAlign.Center)
            nav.card?.let { c -> ResultPanel(c) { store.scan(c.scanId)?.let { nav.open(Screen.Paper(it)) } } }
        }
    }
}

@Composable
private fun ResultPanel(c: ResultCard, click: () -> Unit) = Surface(click, Modifier.fillMaxWidth().testTag("result"), shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.surface) {
    Row(Modifier.padding(16.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        Icon(if (c.known) Icons.Filled.CheckCircle else Icons.Filled.Help, null, Modifier.size(38.dp), if (c.known) good else warn)
        Column(Modifier.weight(1f)) {
            Text(c.name, fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Text(c.quizName, color = soft, fontSize = 14.sp)
            if (c.again) Text(tr("له ورقة سابقة، وتُحتسب هذه.", "He had a paper before; this one counts."), color = warn, fontSize = 13.sp)
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) { Text(c.score, fontSize = 20.sp, fontWeight = FontWeight.Bold); Text("${c.percent}%", color = soft) }
    }
}
