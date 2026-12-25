package pk.jhootcall.app

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class Section(val title: String, val body: String)
data class ScamSummary(val id: String, val title: String, val summary: String)
data class ScamDetail(
    val id: String,
    val title: String,
    val summary: String,
    val how: String,
    val redFlags: List<String>,
    val todo: List<String>,
)
data class Question(val q: String, val options: List<String>, val answer: Int, val why: String)

private fun JSONArray.strings() = List(length()) { getString(it) }
private fun JSONArray.objects() = List(length()) { getJSONObject(it) }

fun parseLearn(json: String) = JSONArray(json).objects().map { Section(it.getString("title"), it.getString("body")) }

fun parseScams(json: String) =
    JSONArray(json).objects().map { ScamSummary(it.getString("id"), it.getString("title"), it.getString("summary")) }

fun parseScam(json: String): ScamDetail {
    val o = JSONObject(json)
    val learn = o.getJSONObject("learn")
    return ScamDetail(
        o.getString("id"),
        o.getString("title"),
        o.getString("summary"),
        learn.getString("how"),
        learn.getJSONArray("red_flags").strings(),
        learn.getJSONArray("do").strings(),
    )
}

fun parseSample(json: String): Map<String, String> {
    val o = JSONObject(json)
    return o.keys().asSequence().associateWith { o.getString(it) }
}

fun parseQuestionnaire(json: String) = JSONArray(json).objects().map {
    Question(it.getString("q"), it.getJSONArray("options").strings(), it.getInt("answer"), it.getString("why"))
}

/** The scam code the app dials on the server. */
fun parseCall(json: String): String = JSONObject(json).getString("code")

/** [lang] is "ur" or "en". */
class Api(private val baseUrl: String) {
    private fun get(path: String): String {
        val conn = URL(baseUrl + path).openConnection() as HttpURLConnection
        conn.connectTimeout = 10_000
        conn.readTimeout = 10_000
        try {
            if (conn.responseCode != 200) error("HTTP ${conn.responseCode}")
            return conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } finally {
            conn.disconnect()
        }
    }

    fun learn(lang: String) = parseLearn(get("/learn?lang=$lang"))
    fun scams(lang: String) = parseScams(get("/scams?lang=$lang"))
    fun scam(id: String, lang: String) = parseScam(get("/scams/$id?lang=$lang"))
    fun sample(id: String, lang: String) = parseSample(get("/scams/$id/sample?lang=$lang"))
    fun questionnaire(id: String, lang: String) = parseQuestionnaire(get("/scams/$id/questionnaire?lang=$lang"))
    fun call(id: String) = parseCall(get("/scams/$id/call"))
}
