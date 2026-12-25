package pk.jhootcall.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

class ApiTest {
    @Test
    fun parsesScam() {
        val scam = parseScam(
            """{"id":"bank_otp","title":"T","summary":"S","learn":{"how":"H","red_flags":["a","b"],"do":["c"]}}"""
        )
        assertEquals("bank_otp", scam.id)
        assertEquals("S", scam.summary)
        assertEquals(listOf("a", "b"), scam.redFlags)
        assertEquals(listOf("c"), scam.todo)
    }

    @Test
    fun parsesQuestionnaire() {
        val q = parseQuestionnaire("""[{"q":"Q","options":["x","y","z"],"answer":2,"why":"W"}]""").single()
        assertEquals(3, q.options.size)
        assertEquals(2, q.answer)
    }

    @Test
    fun parsesCallCode() {
        assertEquals("3", parseCall("""{"code":"3"}"""))
    }

    @Test
    fun everyFieldLabelHasBothLanguages() {
        assertTrue(FIELD_LABELS.values.all { it.first.isNotBlank() && it.second.isNotBlank() })
    }

    /** Runs against the real API container when JHOOT_API is set, e.g. http://api:8000 */
    @Test
    fun worksAgainstLiveServerInBothLanguages() {
        val url = System.getenv("JHOOT_API")
        assumeTrue(!url.isNullOrBlank())
        val api = Api(url!!)
        for (lang in listOf("ur", "en")) {
            assertTrue(api.learn(lang).isNotEmpty())
            val scams = api.scams(lang)
            assertTrue(scams.isNotEmpty())
            for (scam in scams) {
                val detail = api.scam(scam.id, lang)
                assertTrue(detail.how.isNotBlank() && detail.redFlags.isNotEmpty() && detail.todo.isNotEmpty())
                val sample = api.sample(scam.id, lang)
                assertTrue(sample.containsKey("name"))
                assertTrue(sample.keys.all { it in FIELD_LABELS })
                val questions = api.questionnaire(scam.id, lang)
                assertTrue(questions.isNotEmpty() && questions.all { it.answer in it.options.indices })
                assertTrue(api.call(scam.id).isNotBlank())
            }
        }
        assertNotEquals(api.scams("ur").map { it.title }, api.scams("en").map { it.title })
    }
}
