package com.ibnkabed.gradalscan

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.PhotoCamera
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

val soft @Composable get() = MaterialTheme.colorScheme.onSurfaceVariant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Page(title: String, back: (() -> Unit)? = null, actions: @Composable RowScope.() -> Unit = {}, bottom: @Composable () -> Unit = {}, body: @Composable (PaddingValues) -> Unit) {
    Scaffold(
        topBar = {
            TopAppBar({ Text(title, fontWeight = FontWeight.Bold, fontSize = if (back == null) 26.sp else 20.sp, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = { back?.let { IconButton(it, Modifier.testTag("back")) { Icon(Icons.AutoMirrored.Filled.ArrowBack, tr("رجوع", "Back")) } } }, actions = actions)
        },
        bottomBar = bottom, contentWindowInsets = if (back == null) WindowInsets(0) else ScaffoldDefaults.contentWindowInsets, content = body)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Refresh(store: Store, modifier: Modifier, content: @Composable BoxScope.() -> Unit) = PullToRefreshBox(store.syncing, { store.syncNow() }, modifier, content = content)

@Composable
fun Panel(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) =
    Surface(modifier.fillMaxWidth(), RoundedCornerShape(16.dp), MaterialTheme.colorScheme.surfaceContainer, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) { Column(Modifier.padding(vertical = 6.dp), content = content) }

@Composable
fun Line(modifier: Modifier = Modifier, click: (() -> Unit)? = null, content: @Composable RowScope.() -> Unit) =
    Row(modifier.fillMaxWidth().then(if (click != null) Modifier.clickable(onClick = click) else Modifier).heightIn(min = 52.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        Arrangement.spacedBy(12.dp), Alignment.CenterVertically, content)

@Composable
fun Caption(text: String) = Text(text, Modifier.padding(start = 6.dp, end = 6.dp, top = 8.dp), color = soft, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)

@Composable
fun GradeText(g: Pair<Double, Double>, modifier: Modifier = Modifier, big: Boolean = false) =
    Text(ratio(fmt(g.first), fmt(g.second)), modifier, if (percentOf(g) >= 60) good else bad, fontSize = if (big) 24.sp else 16.sp, fontWeight = FontWeight.Bold)

@Composable
fun ScanButton(store: Store, nav: Nav, quizId: String? = null) = Surface(color = MaterialTheme.colorScheme.background) {
    var choosing by remember { mutableStateOf(false) }
    if (choosing) GradingChoice(store, nav, quizId) { choosing = false }
    Button({ if (store.paperQuizzes.any { quizId == null || it.id == quizId }) choosing = true else nav.open(Screen.Scanner) }, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp).height(56.dp).testTag("scan"), shape = RoundedCornerShape(15.dp)) {
        Icon(Icons.Filled.PhotoCamera, null); Spacer(Modifier.width(10.dp)); Text(tr("تصحيح الأوراق", "Grade papers"), fontSize = 18.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
fun Empty(icon: ImageVector, title: String, text: String, button: String? = null, click: () -> Unit = {}) =
    Column(Modifier.fillMaxSize().padding(32.dp), Arrangement.spacedBy(12.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
        Icon(icon, null, Modifier.size(64.dp), soft)
        Text(title, fontSize = 22.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
        Text(text, color = soft, textAlign = TextAlign.Center)
        if (button != null) Button(click, Modifier.padding(top = 8.dp)) { Text(button) }
    }

@Composable
fun Gone(nav: Nav) = Page("", nav::back) { pad ->
    Box(Modifier.padding(pad)) { Empty(Icons.Filled.Delete, tr("حُذف هذا الاختبار من الكمبيوتر", "This test was deleted on the computer"), "") }
}

@Composable
fun Search(value: String, change: (String) -> Unit, hint: String) =
    OutlinedTextField(value, change, Modifier.fillMaxWidth(), placeholder = { Text(hint) }, singleLine = true, shape = RoundedCornerShape(15.dp),
        leadingIcon = { Icon(Icons.Filled.Search, null) })
