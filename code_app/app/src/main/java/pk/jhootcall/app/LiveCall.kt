package pk.jhootcall.app

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/** Microphone and speaker at 8 kHz, 16-bit mono, in 20 ms frames of 160 samples. */
interface AudioIo {
    /** Blocks until one full frame is captured. */
    fun read(frame: ShortArray)
    fun play(frame: ShortArray, length: Int)
    fun close()
}

/**
 * One live call from the app to the server, over a WebSocket on the same address and port as the API.
 * The scam code is part of the address (/call/<code>), so no phone number is involved.
 * Each binary message is 20 ms of 16-bit little-endian 8 kHz mono audio, in both directions.
 */
class LiveCall(
    baseUrl: String,
    code: String,
    private val openAudio: () -> AudioIo,
    private val onState: (State) -> Unit,
) {
    enum class State { CONNECTING, LIVE, ENDED, FAILED }

    private val url = baseUrl.trimEnd('/').replaceFirst("http", "ws") + "/call/$code"
    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .pingInterval(15, TimeUnit.SECONDS)
        .build()
    private val finished = AtomicBoolean(false)
    @Volatile private var running = true
    @Volatile private var live = false
    @Volatile private var audio: AudioIo? = null
    @Volatile private var socket: WebSocket? = null

    fun start() {
        onState(State.CONNECTING)
        socket = client.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val io = try {
                    openAudio()
                } catch (e: Exception) {
                    webSocket.cancel()
                    return
                }
                audio = io
                live = true
                onState(State.LIVE)
                thread(name = "call-mic") { sendMicrophone(webSocket, io) }
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                val io = audio ?: return
                val samples = ShortArray(bytes.size / 2) {
                    ((bytes[2 * it + 1].toInt() shl 8) or (bytes[2 * it].toInt() and 0xFF)).toShort()
                }
                runCatching { io.play(samples, samples.size) }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = finish(State.ENDED)

            // A failure after the call was live, or after the user hung up, is just the call ending.
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) =
                finish(if (live || !running) State.ENDED else State.FAILED)
        })
    }

    /** Ends the call. Safe to call more than once and from any thread. */
    fun hangUp() {
        running = false
        val ws = socket ?: return
        if (live) ws.close(1000, null) else ws.cancel()
    }

    private fun sendMicrophone(ws: WebSocket, io: AudioIo) {
        val frame = ShortArray(FRAME)
        val bytes = ByteArray(FRAME * 2)
        try {
            while (running) {
                io.read(frame)
                for (i in 0 until FRAME) {
                    bytes[2 * i] = frame[i].toInt().toByte()
                    bytes[2 * i + 1] = (frame[i].toInt() shr 8).toByte()
                }
                if (!ws.send(bytes.toByteString())) break
            }
        } catch (e: Exception) {
            // microphone closed because the call ended
        }
    }

    private fun finish(state: State) {
        if (!finished.compareAndSet(false, true)) return
        running = false
        runCatching { audio?.close() }
        client.dispatcher.executorService.shutdown()
        onState(state)
    }

    companion object {
        const val FRAME = 160
    }
}
