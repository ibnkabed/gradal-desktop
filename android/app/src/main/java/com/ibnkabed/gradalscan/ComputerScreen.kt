package com.ibnkabed.gradalscan

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.launch

/** The computer this phone works for: linking, sync, and the app's own two settings. */
@Composable
fun ComputerScreen(store: Store) {
    val context = LocalContext.current; val scope = rememberCoroutineScope()
    var scanning by remember { mutableStateOf(false) }
    var typing by remember { mutableStateOf(false) }
    var code by remember { mutableStateOf("") }
    var linking by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<LinkProblem?>(null) }
    var unlinking by remember { mutableStateOf(false) }
    fun link(text: String) {
        if (linking) return
        problem = null; linking = true
        scope.launch { try { store.link(text); code = "" } catch (e: LinkError) { problem = e.problem } finally { linking = false } }
    }
    val small = @Composable { t: String -> Text(t, Modifier.padding(horizontal = 8.dp), soft, fontSize = 13.sp) }

    Page(tr("الكمبيوتر", "Computer")) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val computer = store.db.computer
            if (computer == null) {
                item { Caption(tr("ربط الكمبيوتر", "Link the computer")) }
                item {
                    Panel {
                        listOf(tr("افتح Gradal Desktop على Windows أو Mac.", "Open Gradal Desktop on Windows or Mac."), tr("اضغط «الجوال» ثم «ربط الجوال».", "Choose “Phone”, then “Link a phone”."),
                            tr("امسح المربع الظاهر بهذا الجوال.", "Scan the square it shows with this phone.")).forEachIndexed { i, t ->
                            Line { Text("${i + 1}", color = MaterialTheme.colorScheme.primary, fontSize = 22.sp, fontWeight = FontWeight.Bold); Text(t) }
                        }
                    }
                }
                item { small(tr("الجوال والكمبيوتر على شبكة Wi-Fi نفسها. لا تمر الدرجات بأي خادم، وكل ما بينهما مشفّر.", "Both on the same Wi-Fi. Grades pass through no server, and everything between the two is encrypted.")) }
                item {
                    Button({ scanning = true }, Modifier.fillMaxWidth().height(54.dp), !linking) { Icon(Icons.Filled.QrCodeScanner, null); Spacer(Modifier.width(10.dp)); Text(tr("مسح الرمز", "Scan the code"), fontSize = 17.sp, fontWeight = FontWeight.Bold) }
                    OutlinedButton({ typing = true }, Modifier.fillMaxWidth().padding(top = 10.dp).height(50.dp).testTag("typeCode"), !linking) { Icon(Icons.Filled.Keyboard, null); Spacer(Modifier.width(10.dp)); Text(tr("كتابة الرمز", "Type the code"), fontSize = 16.sp) }
                    if (linking) Row(Modifier.padding(14.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) { CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.5.dp); Text(tr("يربط الآن…", "Linking…")) }
                    problem?.let { Text(it.text, Modifier.padding(12.dp), bad) }
                }
            } else {
                item {
                    Panel {
                        Line {
                            Icon(Icons.Filled.Computer, null, Modifier.size(34.dp), MaterialTheme.colorScheme.primary)
                            Column { Text(computer.name, fontSize = 18.sp, fontWeight = FontWeight.Bold); Text(tr("مرتبط", "Linked"), color = good) }
                        }
                        Fact(tr("آخر مزامنة", "Last sync"), Stamp.shown(computer.lastSync))
                        Fact(tr("بانتظار الإرسال", "Waiting to be sent"), if (store.waiting == 0) tr("لا شيء", "Nothing") else papersWord(store.waiting), Modifier.testTag("waiting"))
                        store.syncProblem?.let { Line { Text(it.text, color = warn, fontSize = 14.sp) } }
                    }
                }
                item { small(tr("تتزامن الدرجات وحدها كلما كان الجهازان على الشبكة نفسها وGradal Desktop يعمل.", "Grades sync by themselves whenever both are on the same network and Gradal Desktop is running.")) }
                item {
                    Button({ store.syncNow() }, Modifier.fillMaxWidth().height(54.dp).testTag("sync"), !store.syncing) {
                        if (store.syncing) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.5.dp) else Icon(Icons.Filled.Sync, null)
                        Spacer(Modifier.width(10.dp)); Text(if (store.syncing) tr("يزامن الآن…", "Syncing…") else tr("مزامنة الآن", "Sync now"), fontSize = 17.sp, fontWeight = FontWeight.Bold)
                    }
                    TextButton({ unlinking = true }, Modifier.fillMaxWidth().padding(top = 6.dp)) { Text(tr("إلغاء الربط", "Unlink"), color = bad) }
                }
            }
            item {
                Panel {
                    Line {
                        Text(tr("اللغة", "Language"), Modifier.weight(1f))
                        listOf("" to tr("الجوال", "Phone"), "ar" to "العربية", "en" to "English").forEach { (v, name) -> FilterChip(Lang.chosen == v, { store.choose(v) }, { Text(name) }, Modifier.testTag("lang$v")) }
                    }
                    Line(click = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://school-desktop.pages.dev"))) } }) { Text(tr("موقع Gradal", "Gradal website"), color = MaterialTheme.colorScheme.primary) }
                    Line(click = { Support.open(context) }) { Text(tr("الدعم الفني", "Support"), Modifier.testTag("support"), color = MaterialTheme.colorScheme.primary) }
                }
            }
            item { small("Gradal Scan ${BuildConfig.VERSION_NAME} · Copyright (c) 2026 IbnKabed") }
        }
    }
    if (scanning) Dialog({ scanning = false }, DialogProperties(usePlatformDefaultWidth = false)) { CodeScanner({ scanning = false }) { scanning = false; link(it) } }
    if (typing) AlertDialog({ typing = false }, { TextButton({ typing = false; link(code) }, Modifier.testTag("linkTyped"), code.isNotBlank()) { Text(tr("ربط", "Link"), fontWeight = FontWeight.Bold) } },
        dismissButton = { TextButton({ typing = false }) { Text(tr("إلغاء", "Cancel")) } }, title = { Text(tr("رمز الربط", "Link code")) }, text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(tr("اكتب الحروف الظاهرة تحت المربع في الكمبيوتر.", "Type the letters shown under the square on the computer."))
                OutlinedTextField(code, { code = it }, Modifier.fillMaxWidth().testTag("code"), placeholder = { Text("XXXX-XXXX-XXXX-XXXX") }, singleLine = true, textStyle = LocalTextStyle.current.copy(textAlign = TextAlign.Center),
                    keyboardOptions = KeyboardOptions(KeyboardCapitalization.Characters, false, KeyboardType.Ascii))
            }
        })
    store.offeredLink?.let { text ->
        AlertDialog({ store.offeredLink = null }, { TextButton({ store.offeredLink = null; link(text) }) { Text(tr("ربط", "Link"), fontWeight = FontWeight.Bold) } },
            dismissButton = { TextButton({ store.offeredLink = null }) { Text(tr("إلغاء", "Cancel")) } }, title = { Text(tr("الربط بهذا الكمبيوتر؟", "Link with this computer?")) },
            text = { Text(tr("وافق فقط إن كنت مسحت الرمز من شاشة كمبيوترك الآن.", "Accept only if you have just scanned the code on your own computer's screen.")) })
    }
    if (unlinking) Confirm(if (store.waiting > 0) tr("في الجوال ${papersWord(store.waiting)} لم تصل إلى الكمبيوتر، وستُحذف. زامن أولًا.", "${papersWord(store.waiting)} on this phone never reached the computer and will be deleted. Sync first.")
        else tr("تُحذف الاختبارات والدرجات من هذا الجوال، وتبقى في الكمبيوتر.", "Tests and grades are removed from this phone and stay on the computer."), tr("إلغاء الربط", "Unlink"), { unlinking = false }) { store.unlink() }
}
