package com.ibnkabed.gradalscan

import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.text.TextPaint
import android.text.TextUtils
import java.io.ByteArrayOutputStream
import java.io.File

/** One grade record: a table per class, written as a PDF to view, print and send, or as an Excel file. */
class GradeTable(val title: String, val subtitle: String, val footer: String, val pages: List<Page>, val wide: Boolean, val rtl: Boolean) {
    /** Rows: number, name, then the grades; a student with no paper has none, never a zero. */
    class Page(val name: String, val header: List<String>, val rows: List<List<XCell>>)

    fun workbook(): ByteArray = XLSXWriter.workbook(pages.map { p ->
        val middle = maxOf(0, p.header.size - 3)
        XSheet(p.name, rtl, listOf(8.0, 34.0) + List(middle) { if (middle > 8) 6.0 else 16.0 } + 14.0, 13.0,
            listOf(p.header.map { h -> h.toIntOrNull()?.let { XCell.Num(it.toDouble()) } ?: XCell.Text(h) }) + p.rows, true)
    })

    private val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; isLinearText = true; isSubpixelText = true }

    /** A4, each class on its own page or pages. */
    fun pdf(): ByteArray {
        val doc = PdfDocument()
        val w = if (wide) 842f else 595f; val h = if (wide) 595f else 842f
        val margin = 34f; val head = 26f; val top = 54f; val bottom = 20f; val area = w - 2 * margin
        var number = 0
        for (p in pages) {
            val middle = maxOf(0, p.header.size - 3)
            val id = if (wide) 32f else 46f; val last = if (wide) 60f else 92f
            val name = if (middle == 0) area - id - last else if (wide) 150f else (area - id - last - middle * 78f).coerceIn(130f, 210f)
            val widths = listOf(id, name) + List(middle) { (area - id - last - name) / middle } + last
            val room = h - 2 * margin - top - head - bottom
            val row = (room / maxOf(1, p.rows.size)).coerceIn(if (wide) 14f else 18f, if (wide) 19f else 23f)
            val perPage = maxOf(1, (room / row).toInt()); val parts = p.rows.chunked(perPage).ifEmpty { listOf(emptyList()) }
            val size = if (wide) 8.5f else 11f
            parts.forEachIndexed { n, part ->
                val page = doc.startPage(PdfDocument.PageInfo.Builder(w.toInt(), h.toInt(), ++number).create())
                val c = page.canvas
                fun text(s: String, r: RectF, size: Float, bold: Boolean, color: Int) {
                    if (s.isEmpty()) return
                    paint.typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
                    paint.color = color; paint.textSize = size
                    val wide = paint.measureText(s)
                    if (wide > r.width()) paint.textSize = maxOf(size * .62f, size * r.width() / wide)
                    c.drawText(TextUtils.ellipsize(s, paint, r.width() + .5f, TextUtils.TruncateAt.END).toString(), r.centerX(), r.centerY() - (paint.ascent() + paint.descent()) / 2, paint)
                }
                text(title, RectF(margin, margin, w - margin, margin + 22), 16f, true, INK)
                text("${p.name} — $subtitle", RectF(margin, margin + 26, w - margin, margin + 42), 11f, false, SOFT)
                fun line(texts: List<String>, y: Float, height: Float, fill: Int?, bold: Boolean) {
                    var x = if (rtl) w - margin else margin
                    widths.forEachIndexed { i, cell ->
                        if (rtl) x -= cell
                        val r = RectF(x, y, x + cell, y + height)
                        fill?.let { c.drawRect(r, Paint().apply { color = it }) }
                        c.drawRect(r, Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = .5f; color = LINE })
                        val said = texts.getOrElse(i) { "" }; val inside = RectF(r.left + 3, r.top, r.right - 3, r.bottom)
                        val cut = if (bold && i > 1 && i < widths.size - 1) said.lastIndexOf(" (") else -1
                        if (cut > 0) {                                     // a test's name over its points
                            text(said.substring(0, cut), RectF(inside).apply { offset(0f, -height * .22f) }, size, true, INK)
                            text(said.substring(cut + 1), RectF(inside).apply { offset(0f, height * .24f) }, size * .85f, true, INK)
                        } else text(said, inside, size, bold || i == widths.size - 1, INK)
                        if (!rtl) x += cell
                    }
                }
                var y = margin + top
                line(p.header, y, head, HEAD, true)
                y += head
                part.forEachIndexed { k, cells ->
                    line(cells.mapIndexed { i, cell -> when (cell) { is XCell.Num -> fmt(cell.v); is XCell.Text -> cell.s; is XCell.Formula -> cell.f; XCell.Empty -> if (i == cells.size - 1) "—" else "" } },
                        y, row, if (k % 2 == 1) BAND else null, false)
                    y += row
                }
                text(footer + if (parts.size > 1) "  ·  ${n + 1} / ${parts.size}" else "", RectF(margin, h - margin - 6, w - margin, h - margin + 8), 8.5f, false, SOFT)
                doc.finishPage(page)
            }
        }
        return ByteArrayOutputStream().also { doc.writeTo(it); doc.close() }.toByteArray()
    }

    private companion object {
        val INK = Color.rgb(18, 23, 41); val SOFT = Color.rgb(97, 107, 128); val LINE = Color.rgb(184, 191, 204); val HEAD = Color.rgb(252, 237, 219); val BAND = Color.rgb(248, 249, 251)
    }
}

enum class RecordKind { TOTAL, SECTIONS, QUESTIONS;
    val title get() = when (this) { TOTAL -> tr("المجموع", "Totals"); SECTIONS -> tr("الأقسام", "Sections"); QUESTIONS -> tr("الأسئلة", "Questions") }
}

private val Store.footer get() = listOf(db.schoolName, db.teacher).filter { it.isNotEmpty() }.joinToString("  ·  ")
private fun number(s: Student): XCell = s.gradalId.toIntOrNull()?.let { XCell.Num(it.toDouble()) } ?: XCell.Text(s.gradalId)
private fun Store.papers(q: Quiz) = countedScans(q).filter { it.studentId != null }.associateBy { it.studentId!! }

/** One test: the totals, each section, or each question. */
fun Store.record(quiz: Quiz, kind: RecordKind): GradeTable {
    val top = Grading.perQuestionMax(quiz); val sections = quiz.validSections; val papers = papers(quiz)
    fun part(v: List<Double>, s: QuizSection) = v.subList(s.from - 1, s.to).sum()
    val middle = when (kind) {
        RecordKind.TOTAL -> emptyList()
        RecordKind.SECTIONS -> sections.map { "${it.name} (${fmt(part(top, it))})" }
        RecordKind.QUESTIONS -> (1..quiz.questionCount).map { it.toString() }
    }
    val header = listOf(tr("الرقم", "ID"), tr("اسم الطالب", "Student")) + middle + "${tr("المجموع", "Total")} (${fmt(top.sum())})"
    val pages = classes(quiz).map { cls ->
        GradeTable.Page(cls.name, header, students(cls).map { st ->
            val points = papers[st.id]?.let { Grading.perQuestion(quiz, it.answers) }
            listOf(number(st), XCell.Text(st.name)) + if (points == null) List(middle.size + 1) { XCell.Empty }
            else (when (kind) { RecordKind.TOTAL -> emptyList(); RecordKind.SECTIONS -> sections.map { part(points, it) }; RecordKind.QUESTIONS -> points } + points.sum()).map { XCell.Num(it) }
        })
    }
    return GradeTable(quiz.name, kind.title + "  ·  " + quiz.date, footer, pages, kind == RecordKind.QUESTIONS, Lang.isArabic)
}

/** One class: every test it has papers in, oldest first, and each student's average out of 100. */
fun Store.record(cls: SchoolClass): GradeTable {
    val list = students(cls); val ids = list.map { it.id }.toSet()
    val tests = quizzes.reversed().map { it to papers(it) }.filter { (_, p) -> p.keys.any { it in ids } }
    val header = listOf(tr("الرقم", "ID"), tr("اسم الطالب", "Student")) + tests.map { (q, _) -> "${q.name} (${fmt(Grading.perQuestionMax(q).sum())})" } + tr("المتوسط ٪", "Average %")
    val rows = list.map { st ->
        val grades = tests.map { (q, p) -> p[st.id]?.let { Grading.grade(q, it.answers) } }
        val known = grades.filterNotNull().map(::percentOf)
        listOf(number(st), XCell.Text(st.name)) + grades.map { g -> g?.let { XCell.Num(it.first) } ?: XCell.Empty } +
            if (known.isEmpty()) XCell.Empty else XCell.Num(Math.round(known.average()).toDouble())
    }
    return GradeTable(tr("سجل الدرجات", "Grade record"), tr("كل الاختبارات", "All tests"), footer, listOf(GradeTable.Page(cls.name, header, rows)), tests.size > 4, Lang.isArabic)
}

/** Every counted paper with its marks, one page each, in the class lists' order. */
fun Store.gradedPapers(quiz: Quiz): ByteArray {
    val order = classes(quiz).flatMap { students(it) }.mapIndexed { i, s -> s.id to i }.toMap()
    return GradedPage.pdf(countedScans(quiz).sortedWith(compareBy({ order[it.studentId] ?: Int.MAX_VALUE }, { it.gradalId })).asSequence().flatMap { gradedPages(it, quiz) }, bubbleRadius)
}

/** Writes a file to send, named for the teacher. */
fun Store.outFile(name: String, ext: String, data: ByteArray): File {
    val out = File(context.cacheDir, "out").apply { deleteRecursively(); mkdirs() }
    return File(out, "${name.filter { it !in "/\\:?*\"<>|" }.trim().ifEmpty { "Gradal" }}.$ext").apply { writeBytes(data) }
}
