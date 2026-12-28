package com.ibnkabed.gradalscan

import android.content.Context
import android.graphics.*
import android.graphics.pdf.PdfDocument
import android.os.Bundle
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.print.*
import java.io.ByteArrayOutputStream
import java.io.File

/** Drawing in page millimetres with y down on an Android canvas (PDF page or bitmap). */
class MmCanvas(val c: Canvas) {
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { isLinearText = true; isSubpixelText = true }

    enum class Anchor { START, MIDDLE, END }

    fun fillRect(x: Double, y: Double, w: Double, h: Double, color: Int) {
        fill.color = color; c.drawRect(x.toFloat(), y.toFloat(), (x + w).toFloat(), (y + h).toFloat(), fill)
    }

    fun strokeRect(x: Double, y: Double, w: Double, h: Double, color: Int, sw: Double, rx: Double = 0.0) {
        stroke.color = color; stroke.strokeWidth = sw.toFloat()
        val r = RectF(x.toFloat(), y.toFloat(), (x + w).toFloat(), (y + h).toFloat())
        if (rx > 0) c.drawRoundRect(r, rx.toFloat(), rx.toFloat(), stroke) else c.drawRect(r, stroke)
    }

    fun line(x1: Double, y1: Double, x2: Double, y2: Double, color: Int, sw: Double) {
        stroke.color = color; stroke.strokeWidth = sw.toFloat(); stroke.strokeCap = Paint.Cap.BUTT
        c.drawLine(x1.toFloat(), y1.toFloat(), x2.toFloat(), y2.toFloat(), stroke)
    }

    /** A bubble: solid black when filled (no outline), else outlined #555555, 0.2 mm. */
    fun bubble(cx: Double, cy: Double, r: Double, filled: Boolean) {
        if (filled) { fill.color = Color.BLACK; c.drawCircle(cx.toFloat(), cy.toFloat(), r.toFloat(), fill) }
        else { stroke.color = 0xFF555555.toInt(); stroke.strokeWidth = 0.2f; c.drawCircle(cx.toFloat(), cy.toFloat(), r.toFloat(), stroke) }
    }

    fun ring(cx: Double, cy: Double, r: Double, color: Int, sw: Double) {
        stroke.color = color; stroke.strokeWidth = sw.toFloat(); c.drawCircle(cx.toFloat(), cy.toFloat(), r.toFloat(), stroke)
    }

    /** A box's title band: top corners rounded like the box, flat bottom. */
    fun band(x0: Double, y0: Double, x1: Double, y1: Double, r: Double, color: Int) {
        val p = Path().apply {
            moveTo(x0.toFloat(), y1.toFloat()); lineTo(x0.toFloat(), (y0 + r).toFloat())
            quadTo(x0.toFloat(), y0.toFloat(), (x0 + r).toFloat(), y0.toFloat()); lineTo((x1 - r).toFloat(), y0.toFloat())
            quadTo(x1.toFloat(), y0.toFloat(), x1.toFloat(), (y0 + r).toFloat()); lineTo(x1.toFloat(), y1.toFloat()); close()
        }
        fill.color = color; c.drawPath(p, fill)
    }

    fun image(bmp: Bitmap, x: Double, y: Double, w: Double, h: Double) {
        val s = minOf(w / bmp.width, h / bmp.height)
        val dw = bmp.width * s; val dh = bmp.height * s
        val left = x + (w - dw) / 2; val top = y + (h - dh) / 2
        c.drawBitmap(bmp, null, RectF(left.toFloat(), top.toFloat(), (left + dw).toFloat(), (top + dh).toFloat()), Paint(Paint.FILTER_BITMAP_FLAG))
    }

    /** Text at a point in mm: anchor start/middle/end puts the run's left edge/centre/right edge at x; vCenter centres the em box on y. */
    fun text(s: String, x: Double, y: Double, sizeMm: Double, anchor: Anchor = Anchor.START, bold: Boolean = false, color: Int = Color.BLACK, vCenter: Boolean = false) {
        if (s.isEmpty()) return
        text.typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        text.textSize = sizeMm.toFloat(); text.color = color
        val w = text.measureText(s)
        val left = when (anchor) { Anchor.START -> x.toFloat(); Anchor.MIDDLE -> x.toFloat() - w / 2; Anchor.END -> x.toFloat() - w }
        val fm = text.fontMetrics
        val baseline = if (vCenter) y.toFloat() - (fm.ascent + fm.descent) / 2 else y.toFloat()
        c.drawText(s, left, baseline, text)
    }
}

/** A scanned paper as its correction copy: the photo, green rings on accepted letters, red on wrong marks, points and the score. */
object GradedPage {
    class Question(val bubbles: List<List<Double>>, val answer: String, val key: String, val earned: Double)
    class Page(val image: Bitmap?, val questions: List<Question>, val earned: Double, val possible: Double, val scoreLabel: String, val noImage: String, val place: Place = Place.ANSWER_SHEET)

    /** Where the score and the points go: beside an answer sheet's bubbles, or in a question paper's margin, whose first page alone carries the score. */
    enum class Place { ANSWER_SHEET, PAPER_FIRST, PAPER_NEXT }
    /** Right of the frame's corner markers (191.3–197.3 mm), so a mark never lands on one. */
    private const val PAPER_POINTS_X = 201.0

    const val WIDTH_MM = 210.0
    const val HEIGHT_MM = 297.0
    private val green = Color.rgb(0, 158, 61)
    private val red = Color.rgb(219, 20, 20)
    private val grey = Color.rgb(115, 115, 115)

    fun draw(c: MmCanvas, page: Page, r: Double) {
        c.fillRect(0.0, 0.0, WIDTH_MM, HEIGHT_MM, Color.WHITE)
        if (page.image != null) c.c.drawBitmap(page.image, null, RectF(0f, 0f, WIDTH_MM.toFloat(), HEIGHT_MM.toFloat()), Paint(Paint.FILTER_BITMAP_FLAG))
        else c.text(page.noImage, WIDTH_MM / 2, 120.0, 4.0, MmCanvas.Anchor.MIDDLE, color = grey, vCenter = true)
        val ring = r + 0.85
        for (q in page.questions) {
            val first = q.bubbles.firstOrNull() ?: continue; val last = q.bubbles.lastOrNull() ?: continue
            val counted = q.key.isNotEmpty()
            if (counted) Grading.letters.forEachIndexed { i, letter ->
                if (i >= q.bubbles.size) return@forEachIndexed
                val accepted = q.key.contains(letter); val marked = q.answer.contains(letter)
                if (accepted || marked) c.ring(q.bubbles[i][0], q.bubbles[i][1], ring, if (accepted) green else red, 0.5)
            }
            val dir = if (last[0] >= first[0]) 1.0 else -1.0
            val sheet = page.place == Place.ANSWER_SHEET
            val ax = if (sheet) last[0] + dir * (r + 2.1) else PAPER_POINTS_X
            val ay = if (sheet) last[1] else first[1]
            if (counted) c.text(number(q.earned), ax, ay, 2.6, MmCanvas.Anchor.MIDDLE, bold = true, color = if (q.earned > 0) green else red, vCenter = true)
            else c.text("—", ax, ay, 2.6, MmCanvas.Anchor.MIDDLE, bold = true, color = grey, vCenter = true)
        }
        if (page.place == Place.PAPER_NEXT) return
        val bx = if (page.place == Place.ANSWER_SHEET) 157.0 else 86.0; val by = if (page.place == Place.ANSWER_SHEET) 162.0 else 6.0
        val bw = 38.0; val bh = 26.0
        c.c.drawRoundRect(RectF(bx.toFloat(), by.toFloat(), (bx + bw).toFloat(), (by + bh).toFloat()), 2f, 2f, Paint().apply { color = Color.argb(240, 255, 255, 255) })
        c.strokeRect(bx, by, bw, bh, red, 0.6, 2.0)
        val percent = if (page.possible > 0) Math.round(page.earned / page.possible * 100).toInt() else 0
        c.text(page.scoreLabel, bx + bw / 2, by + 4.5, 3.2, MmCanvas.Anchor.MIDDLE, bold = true, color = red, vCenter = true)
        c.text("${number(page.earned)} / ${number(page.possible)}", bx + bw / 2, by + 12.8, 7.0, MmCanvas.Anchor.MIDDLE, bold = true, color = red, vCenter = true)
        c.text("$percent%", bx + bw / 2, by + 21.2, 3.6, MmCanvas.Anchor.MIDDLE, color = red, vCenter = true)
    }

    /** One page at a time: a class's photos do not fit in memory together. */
    fun pdf(pages: Sequence<Page>, r: Double): ByteArray {
        val doc = PdfDocument()
        val k = 72 / 25.4
        pages.forEachIndexed { i, p ->
            val page = doc.startPage(PdfDocument.PageInfo.Builder(Math.round(WIDTH_MM * k).toInt(), Math.round(HEIGHT_MM * k).toInt(), i + 1).create())
            page.canvas.scale(k.toFloat(), k.toFloat())
            draw(MmCanvas(page.canvas), p, r)
            doc.finishPage(page)
            p.image?.recycle()
        }
        return ByteArrayOutputStream().also { doc.writeTo(it); doc.close() }.toByteArray()
    }

    fun image(page: Page, r: Double, pxPerMm: Double = 4.0): Bitmap {
        val bmp = Bitmap.createBitmap((WIDTH_MM * pxPerMm).toInt(), (HEIGHT_MM * pxPerMm).toInt(), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bmp).apply { scale(pxPerMm.toFloat(), pxPerMm.toFloat()) }
        draw(MmCanvas(canvas), page, r)
        return bmp
    }

    /** The pages of one paper under each other, for the screen. */
    fun column(pages: List<Bitmap>): Bitmap {
        if (pages.size == 1) return pages[0]
        val out = Bitmap.createBitmap(pages[0].width, pages.sumOf { it.height }, Bitmap.Config.ARGB_8888)
        val c = Canvas(out); var y = 0f
        for (p in pages) { c.drawBitmap(p, 0f, y, null); y += p.height; p.recycle() }
        return out
    }

    fun number(v: Double) = if (v == Math.rint(v)) v.toLong().toString() else "%g".format(v).trimEnd('0').trimEnd('.')
}

/** Grayscale pictures to and from JPEG (the straightened review copy is kept as JPEG, like the iPhone app). */
object GrayJpeg {
    fun encode(g: GrayImage, quality: Int = 85): ByteArray {
        val px = IntArray(g.width * g.height) { val v = g.at(it); Color.rgb(v, v, v) }
        val bmp = Bitmap.createBitmap(px, g.width, g.height, Bitmap.Config.ARGB_8888)
        return ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.JPEG, quality, it) }.toByteArray()
    }

    fun gray(bmp: Bitmap): GrayImage {
        val px = IntArray(bmp.width * bmp.height)
        bmp.getPixels(px, 0, bmp.width, 0, 0, bmp.width, bmp.height)
        return GrayImage(bmp.width, bmp.height, ByteArray(px.size) { val c = px[it]; ((Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000).toByte() })
    }

    /** Page n (of count) of a question paper's tall picture. */
    fun part(file: File, n: Int, count: Int): Bitmap? = runCatching {
        @Suppress("DEPRECATION") val d = android.graphics.BitmapRegionDecoder.newInstance(file.path, false)!!
        val h = d.height / count
        d.decodeRegion(android.graphics.Rect(0, n * h, d.width, (n + 1) * h), null).also { _ -> d.recycle() }
    }.getOrNull()

    fun bitmap(file: File): Bitmap? = if (file.exists()) BitmapFactory.decodeFile(file.path) else null
}

/** The system print dialog (a printer, or «Save as PDF»). */
object Printing {
    fun printPdf(context: Context, file: File, title: String) {
        val pm = context.getSystemService(Context.PRINT_SERVICE) as PrintManager
        pm.print(title, object : PrintDocumentAdapter() {
            override fun onLayout(old: PrintAttributes?, new: PrintAttributes, cancel: CancellationSignal?, cb: LayoutResultCallback, extras: Bundle?) {
                if (cancel?.isCanceled == true) { cb.onLayoutCancelled(); return }
                cb.onLayoutFinished(PrintDocumentInfo.Builder(file.name).setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT).build(), true)
            }
            override fun onWrite(pages: Array<out PageRange>, dest: ParcelFileDescriptor, cancel: CancellationSignal?, cb: WriteResultCallback) {
                runCatching {
                    file.inputStream().use { input -> ParcelFileDescriptor.AutoCloseOutputStream(dest).use { input.copyTo(it) } }
                    cb.onWriteFinished(arrayOf(PageRange.ALL_PAGES))
                }.onFailure { cb.onWriteFailed(it.message) }
            }
        }, PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build())
    }
}
