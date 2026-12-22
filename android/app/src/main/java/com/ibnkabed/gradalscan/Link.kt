package com.ibnkabed.gradalscan

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import android.os.SystemClock
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.cancelChildren
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.Proxy
import java.net.URL
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

enum class LinkProblem {
    NOT_FOUND, BAD_CODE, REMOVED, BAD_TEXT, SERVER;
    val text get() = when (this) {
        NOT_FOUND -> tr("لم أجد الكمبيوتر. افتح Gradal Desktop فيه، وتأكد أن الجوال والكمبيوتر على شبكة Wi-Fi نفسها.", "Computer not found. Open Gradal Desktop on it, and make sure both are on the same Wi-Fi.")
        BAD_CODE -> tr("الرمز غير صحيح أو انتهى وقته. اطلب رمزًا جديدًا من الكمبيوتر.", "The code is wrong or has expired. Ask the computer for a new one.")
        REMOVED -> tr("أُلغي ربط هذا الجوال من الكمبيوتر. اربطه من جديد.", "This phone was removed on the computer. Link it again.")
        BAD_TEXT -> tr("هذا ليس رمز ربط من Gradal Desktop.", "This is not a link code from Gradal Desktop.")
        SERVER -> tr("رد الكمبيوتر غير مفهوم. حدّث التطبيقين ثم حاول من جديد.", "The computer's reply was not understood. Update both apps and try again.")
    }
}
class LinkError(val problem: LinkProblem) : Exception(problem.name)

/** AES-256-GCM as on the computer (app/gd/sync.py): nonce, ciphertext, tag; the purpose is authenticated with them. */
object Sealed {
    const val ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    private fun cipher(mode: Int, key: ByteArray, nonce: ByteArray, purpose: String) = Cipher.getInstance("AES/GCM/NoPadding").apply {
        init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce)); updateAAD(purpose.toByteArray())
    }
    fun seal(body: JSONObject, key: ByteArray, purpose: String): ByteArray {
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        return nonce + cipher(Cipher.ENCRYPT_MODE, key, nonce, purpose).doFinal(body.toString().toByteArray())
    }
    fun open(data: ByteArray, key: ByteArray, purpose: String): JSONObject = try {
        JSONObject(String(cipher(Cipher.DECRYPT_MODE, key, data.copyOf(12), purpose).doFinal(data, 12, data.size - 12)))
    } catch (e: Exception) { throw LinkError(LinkProblem.SERVER) }
    fun clean(code: String) = code.uppercase().filter { it in ALPHABET }
    fun codeKey(code: String): ByteArray = MessageDigest.getInstance("SHA-256").digest("gradal-desktop-pair:${clean(code)}".toByteArray())
}

/** What the QR code says, gradal://link?h=<addresses>&p=<port>&c=<code>, or what the teacher typed: the code, with or without the address. */
class Invitation(text: String) {
    val hosts: List<String>
    val port: Int
    val code: String

    init {
        val address = Regex("\\d{1,3}(\\.\\d{1,3}){3}")
        if (text.trim().startsWith("gradal://link?")) {
            val fields = text.trim().substringAfter("?").split("&").associate { it.substringBefore("=") to java.net.URLDecoder.decode(it.substringAfter("=", ""), "UTF-8") }
            hosts = fields["h"].orEmpty().split(",").filter(Lan::isPrivate)
            port = fields["p"]?.toIntOrNull() ?: Lan.PORT
            code = Sealed.clean(fields["c"].orEmpty())
        } else {
            hosts = address.findAll(text).map { it.value }.filter(Lan::isPrivate).toList()
            port = Lan.PORT
            code = Sealed.clean(text.replace(address, " "))
        }
        if (code.length != 16 || port !in 1024..65535) throw LinkError(LinkProblem.BAD_TEXT)
    }
}

/** The computer this phone is linked with, and the key only the two of them know. */
data class Computer(val deviceId: String, val key: String, val id: String, val name: String, val hosts: List<String>, val port: Int, val lastSync: String = "") {
    fun json() = JSONObject().put("deviceId", deviceId).put("key", key).put("id", id).put("name", name).put("hosts", JSONArray(hosts)).put("port", port).put("lastSync", lastSync)
    companion object { fun from(o: JSONObject) = Computer(o.getString("deviceId"), o.getString("key"), o.getString("id"), o.optString("name"), o.strings("hosts"), o.optInt("port", Lan.PORT), o.optString("lastSync")) }
}

/** The teacher's own network. */
class Lan(private val context: Context) {
    /** The Wi-Fi itself: a phone whose Wi-Fi has no internet would otherwise send everything over mobile data. */
    private fun wifi(): Network? {
        val cm = context.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION")
        return cm.allNetworks.firstOrNull { n ->
            val c = cm.getNetworkCapabilities(n) ?: return@firstOrNull false
            (c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) && !c.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
        }
    }

    private fun open(host: String, port: Int, path: String, timeout: Int): HttpURLConnection {
        val url = URL("http://$host:$port/$path")
        val c = if (host.startsWith("127.")) url.openConnection(Proxy.NO_PROXY) else wifi()?.openConnection(url, Proxy.NO_PROXY) ?: url.openConnection(Proxy.NO_PROXY)
        return (c as HttpURLConnection).apply { connectTimeout = timeout; readTimeout = maxOf(timeout, 2500); useCaches = false }
    }

    private fun isGradal(host: String, port: Int, id: String?, timeout: Int): Boolean = try {
        val c = open(host, port, "hello", timeout)
        try {
            val hello = JSONObject(c.inputStream.use { String(it.readNBytesCompat(2000)) })
            hello.optString("app") == "gradal-desktop" && (id == null || hello.optString("id") == id)
        } finally { c.disconnect() }
    } catch (e: Exception) { false }

    private fun java.io.InputStream.readNBytesCompat(n: Int): ByteArray {
        val out = ByteArray(n); var at = 0
        while (at < n) { val r = read(out, at, n - at); if (r < 0) break; at += r }
        return out.copyOf(at)
    }

    private suspend fun first(hosts: List<String>, port: Int, id: String?, timeout: Int): String? = coroutineScope {
        if (hosts.isEmpty()) return@coroutineScope null
        val found = Channel<String?>(hosts.size)
        hosts.forEach { h -> launch(Dispatchers.IO) { found.trySend(if (isGradal(h, port, id, timeout)) h else null) } }
        var answer: String? = null
        for (i in hosts.indices) { answer = found.receive(); if (answer != null) break }
        coroutineContext.cancelChildren()
        answer
    }

    private fun own(): List<String> = runCatching {
        NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback && !it.name.startsWith("rmnet") && !it.name.startsWith("tun") }
            .flatMap { it.inetAddresses.toList() }.filterIsInstance<Inet4Address>().mapNotNull { it.hostAddress }.filter(::isPrivate)
    }.getOrDefault(emptyList())

    /** The computer's address. While linking, the phone keeps looking for [patience] milliseconds and three rounds: the computer may be busy. */
    suspend fun find(known: List<String>, port: Int, id: String?, patience: Long = 0): String? {
        val end = SystemClock.elapsedRealtime() + patience
        var timeout = 3000; var rounds = if (patience > 0) 3 else 1
        while (true) {
            look(known, port, id, timeout)?.let { return it }
            rounds--
            if (SystemClock.elapsedRealtime() >= end && rounds <= 0) return null
            timeout = 8000
            delay(1000)
        }
    }

    /** The known addresses first, then every address of the phone's own network. */
    private suspend fun look(known: List<String>, port: Int, id: String?, timeout: Int): String? {
        val emulator = Build.HARDWARE in listOf("ranchu", "goldfish")
        first(known + if (emulator) listOf("10.0.2.2") else emptyList(), port, id, timeout)?.let { return it }
        for (mine in own()) {
            val base = mine.substringBeforeLast(".")
            for (some in (1..254).map { "$base.$it" }.filter { it != mine }.chunked(64)) first(some, port, id, 1500)?.let { return it }
        }
        return null
    }

    private suspend fun post(host: String, port: Int, path: String, body: ByteArray, device: String? = null): ByteArray = withContext(Dispatchers.IO) {
        val c = try {
            open(host, port, path, 6000).apply {
                readTimeout = 60000; requestMethod = "POST"; doOutput = true
                setRequestProperty("Content-Type", "application/octet-stream")
                device?.let { setRequestProperty("x-device", it) }
                setFixedLengthStreamingMode(body.size)
                outputStream.use { it.write(body) }
            }
        } catch (e: java.io.IOException) { throw LinkError(LinkProblem.NOT_FOUND) }
        try {
            when (c.responseCode) {
                200 -> c.inputStream.use { it.readBytes() }
                401 -> throw LinkError(if (path == "pair") LinkProblem.BAD_CODE else LinkProblem.REMOVED)
                else -> throw LinkError(LinkProblem.SERVER)
            }
        } catch (e: java.io.IOException) { throw LinkError(LinkProblem.NOT_FOUND) } finally { c.disconnect() }
    }

    /** Links this phone: the code from the computer's screen seals the request, and the reply brings this phone's own key. */
    suspend fun link(invitation: Invitation): Computer {
        val host = find(invitation.hosts, invitation.port, null, 25_000) ?: throw LinkError(LinkProblem.NOT_FOUND)
        val device = UUID.randomUUID().toString(); val secret = Sealed.codeKey(invitation.code)
        val name = listOf(Build.MANUFACTURER.replaceFirstChar { it.uppercase() }, Build.MODEL).distinct().joinToString(" ")
        val reply = Sealed.open(post(host, invitation.port, "pair", Sealed.seal(JSONObject().put("deviceId", device).put("name", name), secret, "pair")), secret, "pair-reply")
        val key = reply.optString("key")
        if (runCatching { Base64.decode(key, Base64.DEFAULT).size }.getOrDefault(0) != 32 || reply.optString("id").isEmpty()) throw LinkError(LinkProblem.SERVER)
        return Computer(device, key, reply.getString("id"), reply.optString("name"), (listOf(host) + invitation.hosts).distinct(), invitation.port)
    }

    /** One sealed question to the computer. */
    suspend fun ask(computer: Computer, host: String, body: JSONObject): JSONObject = coroutineScope {
        val secret = Base64.decode(computer.key, Base64.DEFAULT)
        async(Dispatchers.Default) {
            Sealed.open(post(host, computer.port, "m", Sealed.seal(body, secret, "${computer.deviceId}:request"), computer.deviceId), secret, "${computer.deviceId}:reply")
        }.await()
    }

    companion object {
        const val PORT = 47815
        fun isPrivate(host: String): Boolean {
            val p = host.split(".").map { it.toIntOrNull() ?: return false }
            return p.size == 4 && p.all { it in 0..255 } && (p[0] == 10 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) || p[0] == 127)
        }
    }
}
