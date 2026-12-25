package pk.jhootcall.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.math.abs

class LiveCallTest {
    /** A silent microphone that counts how much sound the server plays. */
    private class FakeAudio : AudioIo {
        @Volatile var loudSamples = 0
        @Volatile var closed = false
        override fun read(frame: ShortArray) {
            if (closed) throw IllegalStateException("closed")
            Thread.sleep(20)
            frame.fill(0)
        }
        override fun play(frame: ShortArray, length: Int) {
            loudSamples += (0 until length).count { abs(frame[it].toInt()) > 500 }
        }
        override fun close() {
            closed = true
        }
    }

    /**
     * Places a real call the way the phone does when JHOOT_API is set, e.g. http://api:8000.
     * Expects the server to answer and play speech, then hangs up.
     */
    @Test
    fun callsTheServerAndHearsSpeech() {
        val url = System.getenv("JHOOT_API")
        assumeTrue(!url.isNullOrBlank())
        val audio = FakeAudio()
        val states = CopyOnWriteArrayList<LiveCall.State>()
        val call = LiveCall(url!!, "1", openAudio = { audio }, onState = { states += it })
        call.start()

        waitFor(20_000, "call answered") { LiveCall.State.LIVE in states || LiveCall.State.FAILED in states }
        assertTrue("states: $states", LiveCall.State.LIVE in states)

        // The opening line or the busy recording: at least one second of real sound.
        waitFor(60_000, "speech from the server") { audio.loudSamples > 8000 || LiveCall.State.ENDED in states }
        assertTrue("heard ${audio.loudSamples} loud samples", audio.loudSamples > 8000)

        call.hangUp()
        waitFor(10_000, "call ended") { LiveCall.State.ENDED in states }
        assertEquals(listOf(LiveCall.State.CONNECTING, LiveCall.State.LIVE, LiveCall.State.ENDED), states.toList())
        assertTrue(audio.closed)
    }

    private fun waitFor(ms: Long, what: String, done: () -> Boolean) {
        val deadline = System.currentTimeMillis() + ms
        while (!done()) {
            assertTrue("timed out waiting for $what", System.currentTimeMillis() < deadline)
            Thread.sleep(100)
        }
    }
}
