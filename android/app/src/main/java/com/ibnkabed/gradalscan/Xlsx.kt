package com.ibnkabed.gradalscan

import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** One cell of a written sheet. */
sealed interface XCell {
    data object Empty : XCell
    data class Num(val v: Double) : XCell
    data class Text(val s: String) : XCell
    data class Formula(val f: String) : XCell
}

class XSheet(val name: String, val rightToLeft: Boolean, val columnWidths: List<Double>, val defaultWidth: Double, val rows: List<List<XCell>>, val boldFirstRow: Boolean)

/** A minimal .xlsx writer: inline strings, numbers, formulas, bold header row, widths, right-to-left view. */
object XLSXWriter {
    fun columnName(index: Int): String { var n = index + 1; val s = StringBuilder(); while (n > 0) { val r = (n - 1) % 26; s.insert(0, ('A' + r)); n = (n - 1) / 26 }; return s.toString() }

    fun escape(s: String) = buildString {
        for (c in s) when (c) {
            '&' -> append("&amp;"); '<' -> append("&lt;"); '>' -> append("&gt;"); '"' -> append("&quot;")
            else -> if (c.code >= 0x20 || c == '\t' || c == '\n' || c == '\r') append(c)
        }
    }

    fun number(v: Double) = if (v == Math.rint(v) && Math.abs(v) < 1e15) v.toLong().toString() else v.toString()

    fun sheetNames(wanted: List<String>): List<String> {
        val used = HashSet<String>()
        return wanted.mapIndexed { i, raw ->
            var name = raw.filter { it !in ":\\/?*[]" }.trim().ifEmpty { "Sheet${i + 1}" }.take(31)
            var candidate = name; var k = 2
            while (candidate.lowercase() in used) { val suffix = " ($k)"; candidate = name.take(31 - suffix.length) + suffix; k++ }
            used += candidate.lowercase(); candidate
        }
    }

    fun sheetXML(s: XSheet): String {
        val x = StringBuilder("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n")
        x.append("<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">")
        x.append("<sheetViews><sheetView workbookViewId=\"0\"${if (s.rightToLeft) " rightToLeft=\"1\"" else ""}/></sheetViews>")
        x.append("<sheetFormatPr defaultRowHeight=\"15\" defaultColWidth=\"${number(s.defaultWidth)}\"/>")
        val columns = maxOf(s.columnWidths.size, s.rows.maxOfOrNull { it.size } ?: 0)
        if (columns > 0) {
            x.append("<cols>")
            for (c in 0 until columns) x.append("<col min=\"${c + 1}\" max=\"${c + 1}\" width=\"${number(s.columnWidths.getOrElse(c) { s.defaultWidth })}\" customWidth=\"1\"/>")
            x.append("</cols>")
        }
        x.append("<sheetData>")
        s.rows.forEachIndexed { r, row ->
            x.append("<row r=\"${r + 1}\">")
            val style = if (s.boldFirstRow && r == 0) " s=\"1\"" else ""
            row.forEachIndexed { c, cell ->
                val ref = columnName(c) + (r + 1)
                when (cell) {
                    XCell.Empty -> {}
                    is XCell.Num -> x.append("<c r=\"$ref\"$style><v>${number(cell.v)}</v></c>")
                    is XCell.Text -> x.append("<c r=\"$ref\"$style t=\"inlineStr\"><is><t xml:space=\"preserve\">${escape(cell.s)}</t></is></c>")
                    is XCell.Formula -> x.append("<c r=\"$ref\"$style><f>${escape(cell.f)}</f></c>")
                }
            }
            x.append("</row>")
        }
        return x.append("</sheetData></worksheet>").toString()
    }

    fun workbook(input: List<XSheet>): ByteArray {
        val names = sheetNames(input.map { it.name })
        val head = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n"
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            fun add(path: String, text: String) { zip.putNextEntry(ZipEntry(path)); zip.write(text.toByteArray()); zip.closeEntry() }
            add("[Content_Types].xml", head + "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">" +
                "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/>" +
                "<Override PartName=\"/xl/workbook.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/>" +
                "<Override PartName=\"/xl/styles.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml\"/>" +
                input.indices.joinToString("") { "<Override PartName=\"/xl/worksheets/sheet${it + 1}.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml\"/>" } + "</Types>")
            add("_rels/.rels", head + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"xl/workbook.xml\"/></Relationships>")
            add("xl/workbook.xml", head + "<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\"><bookViews><workbookView/></bookViews><sheets>" +
                names.mapIndexed { i, n -> "<sheet name=\"${escape(n)}\" sheetId=\"${i + 1}\" r:id=\"rId${i + 1}\"/>" }.joinToString("") + "</sheets><calcPr calcId=\"191029\" fullCalcOnLoad=\"1\"/></workbook>")
            add("xl/_rels/workbook.xml.rels", head + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
                input.indices.joinToString("") { "<Relationship Id=\"rId${it + 1}\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" Target=\"worksheets/sheet${it + 1}.xml\"/>" } +
                "<Relationship Id=\"rId${input.size + 1}\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles\" Target=\"styles.xml\"/></Relationships>")
            add("xl/styles.xml", head + "<styleSheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><fonts count=\"2\"><font><sz val=\"11\"/><name val=\"Calibri\"/><family val=\"2\"/></font>" +
                "<font><b/><sz val=\"11\"/><name val=\"Calibri\"/><family val=\"2\"/></font></fonts><fills count=\"2\"><fill><patternFill patternType=\"none\"/></fill><fill><patternFill patternType=\"gray125\"/></fill></fills>" +
                "<borders count=\"1\"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count=\"1\"><xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"0\"/></cellStyleXfs>" +
                "<cellXfs count=\"2\"><xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"0\" xfId=\"0\"/><xf numFmtId=\"0\" fontId=\"1\" fillId=\"0\" borderId=\"0\" xfId=\"0\" applyFont=\"1\"/></cellXfs>" +
                "<cellStyles count=\"1\"><cellStyle name=\"Normal\" xfId=\"0\" builtinId=\"0\"/></cellStyles></styleSheet>")
            input.forEachIndexed { i, s -> add("xl/worksheets/sheet${i + 1}.xml", sheetXML(XSheet(names[i], s.rightToLeft, s.columnWidths, s.defaultWidth, s.rows, s.boldFirstRow))) }
        }
        return out.toByteArray()
    }
}
