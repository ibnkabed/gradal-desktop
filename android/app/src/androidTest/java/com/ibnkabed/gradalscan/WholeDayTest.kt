package com.ibnkabed.gradalscan

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.view.accessibility.AccessibilityNodeInfo
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.SemanticsMatcher
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.net.URL
import kotlinx.coroutines.runBlocking

/**
 * Gradal Scan with a real Gradal Desktop server beside the emulator (tools/phone_check.py): link by the typed code, grade a
 * photo of a paper, correct it, enter another by hand, open the records, sync. The computer then checks what reached it.
 * Every screen is kept as a picture.
 */
@RunWith(AndroidJUnit4::class)
class WholeDayTest {
    @get:Rule val rule = createEmptyComposeRule()
    private val tools = InstrumentationRegistry.getInstrumentation()
    private val ctx: Context get() = tools.targetContext
    private val store get() = (ctx.applicationContext as ScanApp).store
    private var step = 0

    /** On a busy machine the emulator's home screen may stop answering, and Android puts its window over the app. */
    private fun putAwaySystemErrors() {
        val end = System.currentTimeMillis() + 10_000
        while (System.currentTimeMillis() < end) {
            val button = tools.uiAutomation.rootInActiveWindow?.let { root -> listOf("android:id/aerr_wait", "android:id/aerr_close").firstNotNullOfOrNull { root.findAccessibilityNodeInfosByViewId(it).firstOrNull() } } ?: return
            button.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            Thread.sleep(500)
        }
        throw AssertionError("An Android error window stays over the app")
    }

    private fun shot(name: String) {
        putAwaySystemErrors()
        rule.waitForIdle(); Thread.sleep(700)
        val folder = File(ctx.getExternalFilesDir(null), "screens").apply { mkdirs() }
        tools.uiAutomation.takeScreenshot()?.let { b -> File(folder, "%02d-%s.png".format(++step, name)).outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
    }

    private fun find(m: SemanticsMatcher) = rule.onAllNodes(m).fetchSemanticsNodes().isNotEmpty()

    private fun wait(m: SemanticsMatcher, ms: Long = 20_000) {
        try { rule.waitUntil(ms) { find(m) } } catch (e: Throwable) { shot("missing"); throw AssertionError("missing: ${m.description}", e) }
    }

    /** Scrolls to it when it is further down the list. */
    private fun tap(m: SemanticsMatcher) {
        putAwaySystemErrors()
        if (runCatching { rule.waitUntil(2_500) { find(m) } }.isFailure) rule.onAllNodes(hasScrollToNodeAction()).onFirst().performScrollToNode(m)
        wait(m, 5_000)
        runCatching { rule.onAllNodes(m).onFirst().performScrollTo() }      // nothing to scroll: it is in a bar
        rule.onAllNodes(m).onFirst().performClick()
        rule.waitForIdle()
    }

    private fun tag(t: String) = tap(hasTestTag(t))
    private fun row(t: String) = tap(hasText(t, substring = true) and hasClickAction())
    private fun shown(t: String) = hasText(t, substring = true)

    @Test fun wholeDay() {
        val c = JSONObject(URL("http://10.0.2.2:47816/case.json").readText())
        val ar = c.getString("language") == "ar"; val quiz = c.getString("quiz"); val student = c.getString("student")
        val photo = File(ctx.cacheDir, "photo.jpg").apply { writeBytes(URL("http://10.0.2.2:47816/photo.jpg").readBytes()) }

        val long = c.getJSONObject("long")
        val pages = Array(long.getInt("pages")) { n ->                  // the last page first: any order will do
            File(ctx.cacheDir, "page-$n.jpg").apply { writeBytes(URL("http://10.0.2.2:47816/page-${long.getInt("pages") - n}.jpg").readBytes()) }.path
        }

        // the link code as the camera's reader sees it
        val qr = GrayJpeg.gray(BitmapFactory.decodeStream(URL("http://10.0.2.2:47816/qr.png").openStream()))
        assertEquals(c.getString("link"), CodeAnalyzer.decode(qr.pixels, qr.width, qr.width, qr.height))

        tools.runOnMainSync { store.unlink(); store.choose(c.getString("language")) }
        val start = Intent(ctx, MainActivity::class.java).putExtra("picture", photo.path).putExtra("pages", pages).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        var scenario = ActivityScenario.launch<MainActivity>(start)
        shot("start")

        tag("tabComputer")
        shot("link")
        tag("typeCode")
        wait(hasTestTag("code"))
        rule.onAllNodes(hasTestTag("code")).onFirst().performTextInput(c.getString("code"))
        tag("linkTyped")
        wait(hasTestTag("sync"), 90_000)
        rule.waitUntil(30_000) { !store.syncing }
        shot("linked")

        // grade a paper
        tag("tabTests")
        wait(shown(quiz))
        shot("tests")
        tag("scan")
        wait(hasTestTag("waySheet"))
        shot("which-paper")
        tag("waySheet")
        wait(hasTestTag("result"), 40_000)
        assertTrue(find(shown(student)))
        shot("graded")

        // the paper with its marks: the double mark is corrected by the teacher
        tag("result")
        wait(hasTestTag("grade"))
        assertTrue(find(hasTestTag("grade") and shown("${c.getInt("right")} / ")))
        Thread.sleep(1500)
        shot("paper")
        tag(c.getString("fix"))
        shot("answers")
        tag("save")
        tag("closeScanner")

        // a question paper: the test, the student, then its pages
        tag("scan")
        tag("wayPaper")
        shot("which-test")
        tag("test-${long.getString("quizId")}")
        wait(hasTestTag("pick"))
        shot("whose-paper")
        row(long.getString("student"))
        wait(hasTestTag("paperDone"), 60_000)
        assertTrue(find(hasTestTag("paperMark") and shown("${long.getInt("right")} / ")))
        shot("question-paper")
        tag("review")
        wait(hasTestTag("grade"))
        assertTrue(find(hasTestTag("grade") and shown("${long.getInt("right")} / ")))
        Thread.sleep(1500)
        shot("question-paper-marks")
        tag("back")
        wait(hasTestTag("pick"))
        shot("whose-next")
        tag("back")

        // the test: a paper entered by hand
        row(quiz)
        wait(hasTestTag("record"))
        shot("test")
        row(c.getString("hand"))
        c.getJSONArray("handTaps").let { a -> for (i in 0 until a.length()) tag(a.getString(i)) }
        shot("byhand")
        tag("save")

        // the grade record
        tag("record")
        wait(hasTestTag("sendPDF"))
        Thread.sleep(1500)
        shot("record")
        tag("kindQUESTIONS")
        Thread.sleep(1500)
        shot("record-questions")
        val q = store.quiz(c.getString("quizId"))!!
        assertTrue(String(store.record(q, RecordKind.TOTAL).pdf().copyOf(5)) == "%PDF-")
        assertTrue(store.gradedPapers(q).size > 50_000)
        File(ctx.getExternalFilesDir(null), "screens/record.xlsx").writeBytes(store.record(q, RecordKind.QUESTIONS).workbook())
        tag("sendPDF")
        Thread.sleep(3500)
        shot("send")
        tools.uiAutomation.performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK)
        Thread.sleep(1000)
        scenario.close()

        // everything is still there after the app is opened again
        assertEquals(store.db.json().toString(), Store(ctx).db.json().toString())
        scenario = ActivityScenario.launch(Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        tag("tabStudents")
        wait(shown(c.getString("className")))
        shot("students")
        row(student)
        wait(shown(quiz))
        shot("student")
        tag("back")
        tag("classRecord")
        wait(hasTestTag("sendPDF"))
        Thread.sleep(1500)
        shot("class-record")
        tag("back")

        tag("tabComputer")
        rule.waitUntil(40_000) { !store.syncing }
        runBlocking { tools.runOnMainSync { store.syncNow() } }
        rule.waitUntil(60_000) { !store.syncing && store.waiting == 0 }
        assertEquals(null, store.syncProblem)
        shot("synced")
        // The row is clickable, so its text and tag are merged into it: look in the unmerged tree.
        rule.onNode(hasScrollToNodeAction(), useUnmergedTree = true).performScrollToNode(hasTestTag("support"))
        shot("support")
        scenario.close()
    }
}
