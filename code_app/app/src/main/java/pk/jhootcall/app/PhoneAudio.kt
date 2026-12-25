package pk.jhootcall.app

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import java.io.IOException

/** The phone's microphone and earpiece or speaker, set up like a normal voice call. */
@SuppressLint("MissingPermission")  // the Live call button asks for the microphone before a call starts
class PhoneAudio(context: Context, speaker: Boolean) : AudioIo {
    private val manager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val record: AudioRecord
    private val track: AudioTrack

    init {
        manager.mode = AudioManager.MODE_IN_COMMUNICATION
        @Suppress("DEPRECATION")
        manager.isSpeakerphoneOn = speaker
        record = AudioRecord(
            MediaRecorder.AudioSource.VOICE_COMMUNICATION,
            RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            maxOf(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), 3200),
        )
        track = AudioTrack(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build(),
            AudioFormat.Builder()
                .setSampleRate(RATE)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .build(),
            maxOf(AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT), 3200),
            AudioTrack.MODE_STREAM,
            AudioManager.AUDIO_SESSION_ID_GENERATE,
        )
        record.startRecording()
        track.play()
    }

    override fun read(frame: ShortArray) {
        var done = 0
        while (done < frame.size) {
            val n = record.read(frame, done, frame.size - done)
            if (n <= 0) throw IOException("microphone stopped")
            done += n
        }
    }

    override fun play(frame: ShortArray, length: Int) {
        track.write(frame, 0, length)
    }

    override fun close() {
        runCatching { record.stop() }
        runCatching { record.release() }
        runCatching { track.stop() }
        runCatching { track.release() }
        @Suppress("DEPRECATION")
        manager.isSpeakerphoneOn = false
        manager.mode = AudioManager.MODE_NORMAL
    }

    private companion object {
        const val RATE = 8000
    }
}
