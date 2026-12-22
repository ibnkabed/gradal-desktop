package com.ibnkabed.gradalscan

import android.app.Application
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.LayoutDirection
import androidx.core.content.FileProvider
import java.io.File
import java.util.Locale

class ScanApp : Application() {
    val store by lazy { Store(this) }
}

/** What is open over the tabs. */
sealed interface Screen {
    data class Test(val id: String) : Screen
    data class TestRecord(val id: String) : Screen
    data class ClassRecord(val id: String) : Screen
    data class Pupil(val id: String) : Screen
    data class Paper(val scan: Scan) : Screen
    data object Scanner : Screen
}

class Nav {
    var tab by mutableIntStateOf(0)
    val stack = mutableStateListOf<Screen>()
    var card by mutableStateOf<ResultCard?>(null)          // the scanner's last paper and count, kept while one of its papers is open
    var count by mutableIntStateOf(0)
    fun open(s: Screen) { if (s == Screen.Scanner) { card = null; count = 0 }; stack += s }
    fun back() { stack.removeLastOrNull() }
}

class MainActivity : ComponentActivity() {
    private val store get() = (application as ScanApp).store
    val nav = Nav()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        nav.tab = savedInstanceState?.getInt("tab") ?: 0
        if (savedInstanceState == null) offer(intent)
        setContent { Root(store, nav) }
    }

    /** The emulator has no paper in front of its camera: the tests hand the scanner a picture. */
    val testPicture get() = if (BuildConfig.DEBUG) intent?.getStringExtra("picture") else null

    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); outState.putInt("tab", nav.tab) }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); offer(intent) }
    override fun onResume() { super.onResume(); store.syncSoon(300) }

    /** A link opened from outside is only offered: the teacher accepts it himself. */
    private fun offer(intent: Intent?) {
        val link = intent?.dataString ?: return
        if (!link.startsWith("gradal://link")) return
        nav.stack.clear(); nav.tab = 2
        store.offeredLink = link
    }
}

private val light = lightColorScheme(primary = Color(0xFFC2410C), onPrimary = Color.White, primaryContainer = Color(0xFFFFE4D1), onPrimaryContainer = Color(0xFF5A1E00),
    secondaryContainer = Color(0xFFFFE4D1), onSecondaryContainer = Color(0xFF5A1E00), background = Color(0xFFFAF8F6), surface = Color(0xFFFAF8F6),
    surfaceContainer = Color.White, surfaceContainerHigh = Color.White, surfaceContainerHighest = Color.White, surfaceContainerLow = Color.White)
private val dark = darkColorScheme(primary = Color(0xFFFFA45C), onPrimary = Color(0xFF3D1500), primaryContainer = Color(0xFF6B2C05), onPrimaryContainer = Color(0xFFFFDCC4),
    secondaryContainer = Color(0xFF6B2C05), onSecondaryContainer = Color(0xFFFFDCC4), background = Color(0xFF14110F), surface = Color(0xFF14110F),
    surfaceContainer = Color(0xFF211C19), surfaceContainerHigh = Color(0xFF2A2421), surfaceContainerHighest = Color(0xFF332C28), surfaceContainerLow = Color(0xFF1C1815))

val good @Composable get() = if (isSystemInDarkTheme()) Color(0xFF5BD68A) else Color(0xFF15803D)
val bad @Composable get() = if (isSystemInDarkTheme()) Color(0xFFFF8A80) else Color(0xFFC62828)
val warn @Composable get() = if (isSystemInDarkTheme()) Color(0xFFFFB74D) else Color(0xFFB45309)

@Composable
fun Root(store: Store, nav: Nav) {
    // Android's own pieces inside the app (the time format, the dialogs' direction) follow the chosen language too
    val config = Configuration(LocalConfiguration.current).apply { setLocale(Locale.forLanguageTag(if (Lang.isArabic) "ar-u-nu-latn" else "en")) }
    MaterialTheme(if (isSystemInDarkTheme()) dark else light) {
        CompositionLocalProvider(LocalLayoutDirection provides if (Lang.isArabic) LayoutDirection.Rtl else LayoutDirection.Ltr, LocalConfiguration provides config) {
            BackHandler(nav.stack.isNotEmpty()) { nav.back() }
            Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                val top = nav.stack.lastOrNull()
                if (top == null) Tabs(store, nav) else key(nav.stack.size, top) {
                    when (top) {
                        is Screen.Test -> TestScreen(store, nav, top.id)
                        is Screen.TestRecord -> store.quiz(top.id)?.let { q ->
                            RecordScreen(store, nav, q.name, if (q.validSections.isEmpty()) listOf(RecordKind.TOTAL, RecordKind.QUESTIONS) else RecordKind.entries, { store.record(q, it) },
                                if (store.countedScans(q).isEmpty()) null else ({ store.gradedPapers(q) }))
                        } ?: Gone(nav)
                        is Screen.ClassRecord -> store.db.classes.firstOrNull { it.id == top.id }?.let { c -> RecordScreen(store, nav, c.name, emptyList(), { store.record(c) }, null) } ?: Gone(nav)
                        is Screen.Pupil -> store.student(top.id)?.let { StudentScreen(store, nav, it) } ?: Gone(nav)
                        is Screen.Paper -> PaperScreen(store, nav, top.scan)
                        Screen.Scanner -> ScannerScreen(store, nav)
                    }
                }
            }
        }
    }
}

/** Three tabs: the tests, the students, the computer. */
@Composable
private fun Tabs(store: Store, nav: Nav) {
    Scaffold(bottomBar = {
        NavigationBar {
            val items = listOf(Triple(tr("الاختبارات", "Tests"), Icons.Filled.Checklist, "tabTests"), Triple(tr("الطلاب", "Students"), Icons.Filled.Groups, "tabStudents"),
                Triple(tr("الكمبيوتر", "Computer"), Icons.Filled.Computer, "tabComputer"))
            items.forEachIndexed { i, (name, icon, tag) ->
                NavigationBarItem(nav.tab == i, { nav.tab = i }, {
                    BadgedBox({ if (i == 2 && store.waiting > 0) Badge { Text("${store.waiting}") } }) { Icon(icon, null) }
                }, Modifier.testTag(tag), label = { Text(name) })
            }
        }
    }) { pad ->
        Box(Modifier.padding(bottom = pad.calculateBottomPadding())) {
            when (nav.tab) { 0 -> TestsScreen(store, nav); 1 -> StudentsScreen(store, nav); else -> ComputerScreen(store) }
        }
    }
}

/** The phone's own share sheet: send, save to files, print services, whatever is installed. */
fun share(context: Context, file: File, mime: String) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
    val send = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    send.clipData = android.content.ClipData.newRawUri(file.name, uri)
    context.startActivity(Intent.createChooser(send, file.name))
}
