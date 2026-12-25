package pk.jhootcall.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

val api = Api(BuildConfig.API_BASE_URL)

// ---------- Language ----------

enum class Lang(val code: String) { UR("ur"), EN("en") }

val LocalLang = compositionLocalOf { Lang.UR }

/** Picks the Urdu or English text for the current language. */
@Composable
@ReadOnlyComposable
fun tr(ur: String, en: String) = if (LocalLang.current == Lang.UR) ur else en

/** Sample data field -> (Urdu label, English label) */
val FIELD_LABELS = mapOf(
    "name" to ("نام" to "Name"),
    "relative_name" to ("رشتہ دار کا نام" to "Relative's name"),
    "bank" to ("بینک" to "Bank"),
    "account_number" to ("اکاؤنٹ نمبر" to "Account number"),
    "card_last4" to ("کارڈ کے آخری چار ہندسے" to "Card last 4 digits"),
    "otp" to ("OTP" to "OTP"),
    "cnic" to ("شناختی کارڈ نمبر" to "ID card number"),
    "wallet_number" to ("موبائل والٹ نمبر" to "Mobile wallet number"),
    "tracking_number" to ("ٹریکنگ نمبر" to "Tracking number"),
    "prize_amount" to ("انعامی رقم" to "Prize amount"),
    "customs_fee" to ("کسٹم فیس" to "Customs fee"),
    "demand_amount" to ("مانگی گئی رقم" to "Amount demanded"),
)

// ---------- Colours ----------
// One accent, orange, used only for things you can tap and for the right answer.
// Everything else is black on white, or white on black in dark mode.

private val LightColors = lightColorScheme(
    primary = Color(0xFFE8590C),
    onPrimary = Color.White,
    background = Color.White,
    onBackground = Color(0xFF111111),
    surface = Color.White,
    onSurface = Color(0xFF111111),
    onSurfaceVariant = Color(0xFF5F5F5F),
    outline = Color(0xFFE8590C),
    outlineVariant = Color(0xFFE3E3E3),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFFFF7A1A),
    onPrimary = Color.Black,
    background = Color.Black,
    onBackground = Color(0xFFF5F5F5),
    surface = Color.Black,
    onSurface = Color(0xFFF5F5F5),
    onSurfaceVariant = Color(0xFFA3A3A3),
    outline = Color(0xFFFF7A1A),
    outlineVariant = Color(0xFF2B2B2B),
)

private val BUTTON_SHAPE = RoundedCornerShape(6.dp)

// ---------- Activity ----------

sealed interface Screen {
    data object Home : Screen
    data object Tricks : Screen
    data class Scam(val id: String) : Screen
    data class Quiz(val id: String) : Screen
    data class Call(val id: String, val code: String, val sample: Map<String, String>) : Screen
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences("settings", Context.MODE_PRIVATE)
        setContent {
            val systemDark = isSystemInDarkTheme()
            var dark by remember {
                mutableStateOf(if (prefs.contains("dark")) prefs.getBoolean("dark", false) else systemDark)
            }
            var lang by remember {
                mutableStateOf(if (prefs.getString("lang", "ur") == "en") Lang.EN else Lang.UR)
            }
            MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                CompositionLocalProvider(
                    LocalLayoutDirection provides if (lang == Lang.UR) LayoutDirection.Rtl else LayoutDirection.Ltr,
                    LocalLang provides lang,
                ) {
                    App(
                        dark = dark,
                        onToggleDark = {
                            dark = !dark
                            prefs.edit().putBoolean("dark", dark).apply()
                        },
                        onToggleLang = {
                            lang = if (lang == Lang.UR) Lang.EN else Lang.UR
                            prefs.edit().putString("lang", lang.code).apply()
                        },
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun App(dark: Boolean, onToggleDark: () -> Unit, onToggleLang: () -> Unit) {
    var screen by remember { mutableStateOf<Screen>(Screen.Home) }
    val goBack: () -> Unit = {
        screen = when (val s = screen) {
            is Screen.Quiz -> Screen.Scam(s.id)
            is Screen.Call -> Screen.Scam(s.id)
            else -> Screen.Home
        }
    }
    BackHandler(enabled = screen != Screen.Home, onBack = goBack)

    val title = when (screen) {
        Screen.Home -> "Jhooti Call"
        Screen.Tricks -> tr("فراڈ کیسے ہوتا ہے؟", "How scams work")
        is Screen.Scam -> ""
        is Screen.Quiz -> tr("فوری کوئز", "Quick quiz")
        is Screen.Call -> tr("لائیو کال", "Live call")
    }
    val colors = MaterialTheme.colorScheme
    Scaffold(
        containerColor = colors.background,
        topBar = {
            Column {
                TopAppBar(
                    title = { Text(title, fontWeight = FontWeight.Bold) },
                    navigationIcon = {
                        if (screen != Screen.Home) {
                            IconButton(onClick = goBack) {
                                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = tr("واپس", "Back"))
                            }
                        }
                    },
                    actions = {
                        // Each button names what you switch to.
                        TextButton(onClick = onToggleLang) { Text(tr("English", "اردو")) }
                        TextButton(onClick = onToggleDark) {
                            Text(if (dark) tr("لائٹ", "Light") else tr("ڈارک", "Dark"))
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = colors.background,
                        titleContentColor = colors.onBackground,
                        navigationIconContentColor = colors.onBackground,
                    ),
                )
                HorizontalDivider(color = colors.outlineVariant)
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            when (val s = screen) {
                Screen.Home -> HomeScreen(onTricks = { screen = Screen.Tricks }, onScam = { screen = Screen.Scam(it) })
                Screen.Tricks -> TricksScreen()
                is Screen.Scam -> ScamScreen(
                    s.id,
                    onQuiz = { screen = Screen.Quiz(s.id) },
                    onCall = { code, sample -> screen = Screen.Call(s.id, code, sample) },
                )
                is Screen.Quiz -> QuizScreen(s.id, onDone = { screen = Screen.Scam(s.id) })
                is Screen.Call -> CallScreen(s.code, s.sample, onDone = { screen = Screen.Scam(s.id) })
            }
        }
    }
}

// ---------- Building blocks ----------

/** Runs a server request off the main thread and shows a spinner, the result, or a retry button. */
@Composable
fun <T> Loaded(key: Any?, fetch: () -> T, content: @Composable (T) -> Unit) {
    var attempt by remember { mutableIntStateOf(0) }
    var result by remember(key) { mutableStateOf<Result<T>?>(null) }
    LaunchedEffect(key, attempt) {
        result = null
        result = withContext(Dispatchers.IO) { runCatching(fetch) }
    }
    val r = result
    when {
        r == null -> Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
            CircularProgressIndicator()
        }
        r.isSuccess -> content(r.getOrThrow())
        else -> Column(Modifier.padding(vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(tr("سرور سے رابطہ نہیں ہو سکا", "Could not reach the server"), fontWeight = FontWeight.Bold)
            MainButton(tr("دوبارہ کوشش کریں", "Try again")) { attempt++ }
        }
    }
}

@Composable
fun Page(content: @Composable () -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)) {
        content()
        Spacer(Modifier.height(24.dp))
    }
}

/** A part of a screen: a heading, then its content. Sections are separated by a thin line, not boxes. */
@Composable
fun Section(title: String, first: Boolean = false, content: @Composable () -> Unit) {
    if (!first) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
    Column(Modifier.fillMaxWidth().padding(vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        content()
    }
}

/** A row you can tap to open something. The orange arrow marks it as tappable. */
@Composable
fun LinkRow(title: String, detail: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(detail, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(12.dp))
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
    }
}

@Composable
fun Bullets(items: List<String>) {
    items.forEach { item ->
        Row {
            Text("–", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.width(10.dp))
            Text(item)
        }
    }
}

@Composable
fun MainButton(text: String, onClick: () -> Unit) {
    Button(onClick = onClick, modifier = Modifier.fillMaxWidth().height(52.dp), shape = BUTTON_SHAPE) {
        Text(text, fontWeight = FontWeight.Bold)
    }
}

@Composable
fun SecondButton(text: String, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, modifier = Modifier.fillMaxWidth().height(52.dp), shape = BUTTON_SHAPE) {
        Text(text, fontWeight = FontWeight.Bold)
    }
}

// ---------- Screens ----------

@Composable
fun HomeScreen(onTricks: () -> Unit, onScam: (String) -> Unit) = Page {
    Column(Modifier.padding(vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(
            tr("اصلی فراڈ کال سے پہلے نقلی کال پر مشق کریں۔", "Practice with a fake scammer before a real one calls."),
            style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold,
        )
    }

    Section(tr("کال کی مشق کریں", "Practice a call")) {
        val lang = LocalLang.current.code
        Loaded(lang, { api.scams(lang) }) { scams ->
            Column {
                scams.forEachIndexed { i, scam ->
                    if (i > 0) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    LinkRow(scam.title, scam.summary) { onScam(scam.id) }
                }
            }
        }
    }

    Section(tr("فراڈیے کی چالیں", "The scammer's tricks")) {
        LinkRow(
            tr("فراڈ کیسے ہوتا ہے؟", "How scams work"),
            tr("مرحلے، نشانیاں اور بچاؤ کے اصول", "Stages, warning signs and safety rules"),
            onTricks,
        )
    }
}

@Composable
fun TricksScreen() = Page {
    val lang = LocalLang.current.code
    Loaded(lang, { api.learn(lang) }) { sections ->
        Column {
            sections.forEachIndexed { i, section ->
                Section(section.title, first = i == 0) { Text(section.body) }
            }
        }
    }
}

/** The made-up details the caller uses in practice, as a plain two-column list. */
@Composable
fun SampleData(sample: Map<String, String>) {
    Text(
        tr("یہ معلومات فرضی ہیں۔ مشق میں صرف یہی استعمال کریں، اپنی اصلی معلومات کبھی نہ بتائیں۔", "These details are made up. Use only these in practice, never your real ones."),
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    Column {
        sample.entries.forEachIndexed { i, (key, value) ->
            if (i > 0) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                val label = FIELD_LABELS[key]
                Text(if (label == null) key else tr(label.first, label.second), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(value, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
fun ScamScreen(id: String, onQuiz: () -> Unit, onCall: (String, Map<String, String>) -> Unit) {
    val context = LocalContext.current
    val lang = LocalLang.current.code
    Page {
        Loaded(id to lang, { Triple(api.scam(id, lang), api.sample(id, lang), api.call(id)) }) { (scam, sample, code) ->
            // The live call needs the microphone. Ask once, then start the call.
            val askMic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
                if (granted) onCall(code, sample)
            }
            Column {
                Column(Modifier.padding(vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(scam.title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                    Text(scam.summary, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }

                Section(tr("مشق کریں", "Practice")) {
                    MainButton(tr("نقلی فراڈیے کو کال کریں", "Call the fake scammer")) {
                        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                            onCall(code, sample)
                        } else {
                            askMic.launch(Manifest.permission.RECORD_AUDIO)
                        }
                    }
                    SecondButton(tr("فوری کوئز", "Quick quiz"), onQuiz)
                    Text(
                        tr("فراڈیا اردو میں بات کرتا ہے۔ آپ اردو یا انگریزی میں بول سکتے ہیں۔", "The scammer speaks Urdu. You can speak Urdu or English."),
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                Section(tr("آپ کی فرضی معلومات", "Your made-up details")) { SampleData(sample) }
                Section(tr("یہ فراڈ کیسے ہوتا ہے", "How this scam works")) { Text(scam.how) }
                Section(tr("خطرے کی نشانیاں", "Warning signs")) { Bullets(scam.redFlags) }
                Section(tr("آپ کیا کریں", "What to do")) { Bullets(scam.todo) }
            }
        }
    }
}

/** Calls the server (same address as the API) and shows the made-up details while the fake scammer talks. */
@Composable
fun CallScreen(code: String, sample: Map<String, String>, onDone: () -> Unit) {
    val context = LocalContext.current.applicationContext
    val view = LocalView.current
    var state by remember { mutableStateOf(LiveCall.State.CONNECTING) }
    var seconds by remember { mutableIntStateOf(0) }
    val call = remember {
        LiveCall(BuildConfig.API_BASE_URL, code, openAudio = { PhoneAudio(context, speaker = true) }, onState = { state = it })
    }
    DisposableEffect(Unit) {
        view.keepScreenOn = true
        call.start()
        onDispose {
            call.hangUp()
            view.keepScreenOn = false
        }
    }
    LaunchedEffect(state) {
        while (state == LiveCall.State.LIVE) {
            delay(1000)
            seconds++
        }
    }
    val colors = MaterialTheme.colorScheme
    val active = state == LiveCall.State.CONNECTING || state == LiveCall.State.LIVE
    Page {
        Column(Modifier.fillMaxWidth().padding(vertical = 24.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                when (state) {
                    LiveCall.State.CONNECTING -> tr("کال مل رہی ہے…", "Connecting…")
                    LiveCall.State.LIVE -> tr("کال جاری ہے", "Call in progress")
                    LiveCall.State.ENDED -> tr("کال ختم ہو گئی", "Call ended")
                    LiveCall.State.FAILED -> tr("کال نہیں مل سکی", "Could not connect the call")
                },
                color = if (state == LiveCall.State.LIVE) colors.primary else colors.onSurfaceVariant,
                fontWeight = FontWeight.Bold,
            )
            Text("%d:%02d".format(seconds / 60, seconds % 60), style = MaterialTheme.typography.displayMedium, fontWeight = FontWeight.Bold)
            when (state) {
                LiveCall.State.CONNECTING -> LinearProgressIndicator(Modifier.fillMaxWidth())
                LiveCall.State.LIVE -> Text(
                    tr("بولنے کے بعد جواب کا انتظار کریں۔", "After you speak, wait for the reply."),
                    color = colors.onSurfaceVariant,
                )
                LiveCall.State.FAILED -> Text(
                    tr("انٹرنیٹ اور سرور چیک کریں۔", "Check your internet connection and the server."),
                    color = colors.onSurfaceVariant,
                )
                LiveCall.State.ENDED -> {}
            }
        }
        if (active) {
            // Hanging up is the one button that is not orange: black on white, white on black.
            Button(
                onClick = { call.hangUp() },
                modifier = Modifier.fillMaxWidth().height(56.dp),
                shape = BUTTON_SHAPE,
                colors = ButtonDefaults.buttonColors(containerColor = colors.onBackground, contentColor = colors.background),
            ) { Text(tr("کال ختم کریں", "Hang up"), fontWeight = FontWeight.Bold) }
        } else {
            MainButton(tr("واپس", "Back"), onDone)
        }
        Spacer(Modifier.height(20.dp))
        Section(tr("آپ کی فرضی معلومات", "Your made-up details")) { SampleData(sample) }
    }
}

@Composable
fun QuizScreen(id: String, onDone: () -> Unit) {
    val lang = LocalLang.current.code
    val colors = MaterialTheme.colorScheme
    Page {
        Loaded(id to lang, { api.questionnaire(id, lang) }) { questions ->
            var index by remember { mutableIntStateOf(0) }
            var picked by remember { mutableStateOf<Int?>(null) }
            var score by remember { mutableIntStateOf(0) }
            Column(Modifier.padding(vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                LinearProgressIndicator(
                    progress = { index.toFloat() / questions.size },
                    modifier = Modifier.fillMaxWidth(),
                    trackColor = colors.outlineVariant,
                )
                if (index >= questions.size) {
                    Text(tr("آپ کا اسکور", "Your score"), color = colors.onSurfaceVariant, fontWeight = FontWeight.Bold)
                    Text("$score / ${questions.size}", style = MaterialTheme.typography.displayMedium, fontWeight = FontWeight.Bold)
                    MainButton(tr("دوبارہ کریں", "Try again")) {
                        index = 0
                        score = 0
                        picked = null
                    }
                    SecondButton(tr("واپس", "Back"), onDone)
                } else {
                    val question = questions[index]
                    val chosen = picked
                    Text(
                        tr("سوال ${index + 1} / ${questions.size}", "Question ${index + 1} of ${questions.size}"),
                        color = colors.onSurfaceVariant,
                    )
                    Text(question.q, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                    question.options.forEachIndexed { i, option ->
                        // After answering: the right answer is outlined in orange, a wrong pick is struck through.
                        val right = chosen != null && i == question.answer
                        val wrong = chosen == i && i != question.answer
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .border(if (right) 2.dp else 1.dp, if (right) colors.primary else colors.outlineVariant, BUTTON_SHAPE)
                                .clickable(enabled = chosen == null) {
                                    picked = i
                                    if (i == question.answer) score++
                                }
                                .padding(16.dp),
                        ) {
                            Text(
                                option,
                                Modifier.weight(1f),
                                color = if (wrong) colors.onSurfaceVariant else colors.onBackground,
                                textDecoration = if (wrong) TextDecoration.LineThrough else null,
                            )
                            if (right) Text("✓", color = colors.primary, fontWeight = FontWeight.Bold)
                        }
                    }
                    if (chosen != null) {
                        val correct = chosen == question.answer
                        Text(
                            if (correct) tr("درست", "Correct") else tr("غلط", "Wrong"),
                            color = if (correct) colors.primary else colors.onBackground,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(question.why)
                        MainButton(tr("اگلا", "Next")) {
                            picked = null
                            index++
                        }
                    }
                }
            }
        }
    }
}
