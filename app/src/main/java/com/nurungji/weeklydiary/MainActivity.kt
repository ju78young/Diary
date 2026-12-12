package com.nurungji.weeklydiary

import android.app.Activity
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.OpenableColumns
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import java.io.File

/**
 * 누룽지 주간 다이어리 — 안드로이드 껍데기.
 * assets/www 의 로컬 웹앱을 WebView 로 띄우고, 파일 선택·저장, PDF 출력, 구글 OAuth 를 네이티브로 처리한다.
 */
class MainActivity : ComponentActivity() {

    lateinit var webView: WebView
        private set

    lateinit var bridge: WebAppBridge
        private set

    /** 원터치 구글 계정 연결 (Android 네이티브 OAuth) */
    lateinit var googleAccount: GoogleAccount
        private set

    /** 앱 내 한국어 OCR */
    var ocrReader: OcrReader? = null
        private set

    /** 구글 동의 화면(PendingIntent) 결과를 GoogleAccount 로 넘긴다. */
    private val authResolution =
        registerForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { result ->
            googleAccount.onResolutionResult(result.resultCode, result.data)
        }

    private var fileChooserCallback: ValueCallback<Array<Uri>>? = null

    // 고른 사진을 네이티브에서 먼저 줄이는 일 (v1.1.9) — 화면을 막지 않게 별도 실에서 돌린다
    private var pickWantsImages = false
    // 사진 선택 화질 (v1.3.3) — 일간·계좌·월별 메모 모두 원본 해상도·화질 그대로 받는다
    // (모드는 호환을 위해 남겨 둔다: 두 모드가 같은 규칙으로 동작한다)
    private var photoPickMode = PhotoPrep.MODE_DAILY
    private var pickMode = PhotoPrep.MODE_DAILY
    private val photoPrep = java.util.concurrent.Executors.newSingleThreadExecutor()
    private val uiHandler = android.os.Handler(android.os.Looper.getMainLooper())

    // 백업 파일 저장(SAF CreateDocument)
    private var pendingDocId: String? = null
    private var pendingDocFile: File? = null

    // 백업 파일 열기(SAF OpenDocument)
    private var pendingPickId: String? = null

    private val pickFiles =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val cb = fileChooserCallback
            fileChooserCallback = null
            if (cb == null) return@registerForActivityResult
            if (result.resultCode == Activity.RESULT_OK) {
                val data = result.data
                val clip = data?.clipData
                val uris: Array<Uri>? = when {
                    clip != null && clip.itemCount > 0 -> Array(clip.itemCount) { i -> clip.getItemAt(i).uri }
                    data?.data != null -> arrayOf(data.data!!)
                    else -> null
                }
                if (uris == null || uris.isEmpty()) {
                    cb.onReceiveValue(null)
                    return@registerForActivityResult
                }
                if (!pickWantsImages) {
                    cb.onReceiveValue(uris)
                    return@registerForActivityResult
                }
                // 사진이면 WebView 에 넘기기 전에 여기서 한 번 손본다 — 원본(수천만 화소)을
                // 그대로 디코드하던 것이 사진 추가가 느리던 가장 큰 원인이었다.
                // v1.3.3 부터는 일간·계좌 사진도 원본 화질이라, 회전 보정이 필요할 때만 다시 담는다.
                val mode = pickMode
                val app = this
                webView.post { try { webView.evaluateJavascript("window.NurungjiApp && window.NurungjiApp.photoPrep(true, ${uris.size})", null) } catch (t: Throwable) { } }
                photoPrep.execute {
                    val dir = File(cacheDir, "pick")
                    PhotoPrep.cleanCache(dir)
                    val prepared = Array(uris.size) { i ->
                        try {
                            val small = PhotoPrep.prepare(app, uris[i], dir, mode)
                            if (small != null) PhotoPrep.uriFor(app, small) else uris[i]
                        } catch (t: Throwable) {
                            uris[i]               // 손보지 못하면 원본 그대로 넘긴다
                        }
                    }
                    uiHandler.post {
                        try {
                            webView.evaluateJavascript("window.NurungjiApp && window.NurungjiApp.photoPrep(false, 0)", null)
                        } catch (t: Throwable) { }
                        try { cb.onReceiveValue(prepared) } catch (t: Throwable) { /* 화면이 닫혔으면 무시 */ }
                    }
                }
            } else {
                cb.onReceiveValue(null)
            }
        }

    private val createDoc =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val id = pendingDocId
            val file = pendingDocFile
            pendingDocId = null
            pendingDocFile = null
            if (id == null || file == null) return@registerForActivityResult

            var ok = false
            var detail = "저장 취소"
            try {
                val uri = result.data?.data
                if (result.resultCode == Activity.RESULT_OK && uri != null) {
                    contentResolver.openOutputStream(uri)?.use { out ->
                        file.inputStream().use { input -> input.copyTo(out) }
                    } ?: throw IllegalStateException("파일을 열 수 없습니다")
                    ok = true
                    detail = uri.toString()
                }
            } catch (t: Throwable) {
                detail = t.message ?: "저장 실패"
            } finally {
                file.delete()
            }
            bridge.onSaveDone(id, ok, detail)
        }

    private val openDoc =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val id = pendingPickId
            pendingPickId = null
            if (id == null) return@registerForActivityResult
            val uri = result.data?.data
            if (result.resultCode != Activity.RESULT_OK || uri == null) {
                bridge.onPickDone(id, false, "", 0L)
                return@registerForActivityResult
            }
            try {
                val target = File(cacheDir, "pk_$id.bin")
                contentResolver.openInputStream(uri)?.use { input ->
                    target.outputStream().use { out -> input.copyTo(out) }
                } ?: throw IllegalStateException("파일을 읽을 수 없습니다")
                bridge.onPickDone(id, true, displayName(uri) ?: "가져온파일", target.length())
            } catch (t: Throwable) {
                bridge.onPickDone(id, false, t.message ?: "읽기 실패", 0L)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        /* v1.5.9 — PDF 출력 수정의 핵심.
           안드로이드 L 부터 WebView 는 ‘지금 보이는 부분’만 그린다. 그 상태로 인쇄하면
           화면 밖으로 넘어간 장(한 달·1년 PDF 의 2장째부터)이 빈 장으로 찍히거나
           아예 출력되지 않았다. 이 함수는 WebView 를 만들기 **전에** 불러야 한다. */
        try {
            WebView.enableSlowWholeDocumentDraw()
        } catch (t: Throwable) {
            // 오래된 기기 — 그대로 진행한다
        }
        setContentView(R.layout.activity_main)

        webView = findViewById(R.id.webView)
        setupWebView()

        googleAccount = GoogleAccount(this)
        ocrReader = OcrReader(this)
        bridge = WebAppBridge(this, webView, googleAccount, ocrReader!!)
        webView.addJavascriptInterface(bridge, "NurungjiBridge")

        webView.loadUrl("file:///android_asset/www/index.html")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = handleBack()
        })
    }

    private fun setupWebView() {
        val s = webView.settings
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.databaseEnabled = true
        s.allowFileAccess = true
        s.allowContentAccess = true
        s.mediaPlaybackRequiresUserGesture = false
        s.loadsImagesAutomatically = true
        s.useWideViewPort = true
        s.loadWithOverviewMode = false
        s.textZoom = 100
        s.setSupportZoom(false)
        s.builtInZoomControls = false
        s.displayZoomControls = false
        s.cacheMode = WebSettings.LOAD_NO_CACHE     // 덮어 설치 뒤 예전 app.js·styles.css 가 캐시에 남지 않게 (v1.4.1)
        s.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW

        webView.setBackgroundColor(Color.parseColor("#FBF6EC"))
        // 업데이트 직후 한 번 비운다 — 앱 안 자산(file:///android_asset)은 다시 읽으면 그만이라 손해가 없다
        webView.clearCache(true)
        webView.isVerticalScrollBarEnabled = true

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url ?: return false
                val scheme = url.scheme ?: return false
                if (scheme == "file") return false
                if ((scheme == "http" || scheme == "https") && url.host != "127.0.0.1") {
                    // 외부 안내 링크는 기본 브라우저로
                    return try {
                        startActivity(Intent(Intent.ACTION_VIEW, url))
                        true
                    } catch (t: Throwable) {
                        false
                    }
                }
                return false
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams
            ): Boolean {
                fileChooserCallback?.onReceiveValue(null)
                fileChooserCallback = filePathCallback
                // 사진 고르기(image/*)일 때만 네이티브에서 줄인다 (.ics·백업 파일은 그대로)
                val types = fileChooserParams.acceptTypes?.map { it.trim().lowercase() } ?: emptyList()
                pickWantsImages = types.isNotEmpty() && types.all { it.startsWith("image/") }
                pickMode = photoPickMode          // 지금 열리는 선택창의 화질 모드 (v1.2.3)
                return try {
                    pickFiles.launch(fileChooserParams.createIntent())
                    true
                } catch (t: Throwable) {
                    fileChooserCallback = null
                    false
                }
            }
        }
    }

    /** 웹 화면이 먼저 처리(모달 닫기, 일간→주간 등)하고, 아니면 앱 종료. */
    private fun handleBack() {
        webView.evaluateJavascript(
            "(function(){try{return (window.NurungjiApp && window.NurungjiApp.handleBack()) ? 'true' : 'false';}catch(e){return 'false';}})()"
        ) { value ->
            val handled = value != null && value.contains("true")
            if (!handled) finish()
        }
    }

    /** 웹 화면이 파일을 고르기 전에 어느 화질로 받을지 알려 준다 (v1.2.3).
     *  "memo" — 월별 메모: 원본 해상도·화질 그대로. 그 밖("daily")은 긴 변 1080px 로 줄여 넘긴다. */
    fun setPhotoPickMode(mode: String) {
        photoPickMode = if (mode.equals("memo", ignoreCase = true)) PhotoPrep.MODE_MEMO else PhotoPrep.MODE_DAILY
    }

    /** 구글 동의 화면·계정 선택 창을 띄운다(GoogleAccount 가 부른다). */
    fun launchAuthResolution(pendingIntent: PendingIntent) {
        try {
            authResolution.launch(IntentSenderRequest.Builder(pendingIntent.intentSender).build())
        } catch (t: Throwable) {
            Toast.makeText(this, "구글 계정 창을 열 수 없습니다: ${t.message}", Toast.LENGTH_LONG).show()
            googleAccount.onResolutionResult(Activity.RESULT_CANCELED, null)
        }
    }

    /** 안드로이드 시스템 'PDF로 저장' 창을 연다. */
    fun printToPdf(title: String, landscape: Boolean = false) {
        runOnUiThread {
            try {
                val pm = getSystemService(Context.PRINT_SERVICE) as PrintManager
                val adapter = webView.createPrintDocumentAdapter(title)
                // 가로 인쇄는 용지 크기를 landscape 로 바꿔 지정한다(PrintAttributes.Builder 에 방향 설정은 없다)
                val paper = if (landscape) PrintAttributes.MediaSize.ISO_A4.asLandscape()
                            else PrintAttributes.MediaSize.ISO_A4
                val attrs = PrintAttributes.Builder()
                    .setMediaSize(paper)
                    .setMinMargins(PrintAttributes.Margins.NO_MARGINS)
                    .build()
                pm.print(title, adapter, attrs)
                // 인쇄 창이 뜨면 앱 화면은 비켜 준다 — 시스템이 인쇄할 내용을 찍는 동안
                // 다른 창이 위에 남아 있으면 빈 장이 되기 쉽다 (v1.5.9)
                Toast.makeText(this, "인쇄 대상에서 ‘PDF로 저장’을 고르세요", Toast.LENGTH_LONG).show()
            } catch (t: Throwable) {
                Toast.makeText(this, "PDF 저장 창을 열 수 없습니다: ${t.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    fun launchCreateDocument(id: String, name: String, mime: String, file: File) {
        runOnUiThread {
            pendingDocId = id
            pendingDocFile = file
            val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = if (mime.isEmpty()) "application/json" else mime
                putExtra(Intent.EXTRA_TITLE, name)
            }
            try {
                createDoc.launch(intent)
            } catch (t: Throwable) {
                bridge.onSaveDone(id, false, t.message ?: "저장 창을 열 수 없습니다")
            }
        }
    }

    fun launchOpenDocument(id: String, mime: String) {
        runOnUiThread {
            pendingPickId = id
            val types = mime.split(",")
                .map { it.trim() }
                .filter { it.contains("/") }
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = types.firstOrNull() ?: "*/*"
                if (types.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
            }
            try {
                openDoc.launch(intent)
            } catch (t: Throwable) {
                bridge.onPickDone(id, false, t.message ?: "파일 창을 열 수 없습니다", 0L)
            }
        }
    }

    /**
     * 내려받은 APK 의 안드로이드 설치 화면을 연다 (v1.5.5).
     * [알 수 없는 앱 설치] 권한이 없으면 그 설정 화면을 먼저 열고, 허용한 뒤 다시 누르면 된다.
     * 덮어설치라 기록·사진·구글 동기화 설정은 그대로 남는다(같은 패키지·같은 서명 키).
     */
    fun openUpdateInstaller(id: String, file: File) {
        runOnUiThread {
            if (!file.isFile) {
                bridge.onInstallResult(id, false, "내려받은 파일이 없습니다")
                return@runOnUiThread
            }
            if (!packageManager.canRequestPackageInstalls()) {
                bridge.onInstallResult(id, false, "permission")
                Toast.makeText(this, "설정에서 이 앱의 [알 수 없는 앱 설치]를 허용해 주세요", Toast.LENGTH_LONG).show()
                try {
                    startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))
                } catch (t: Throwable) {
                    // 설정 화면이 없는 기기는 매니저가 안내를 띄운다
                }
                return@runOnUiThread
            }
            // 설치 파일이 지금 앱보다 새 판인지 먼저 본다 (v1.6.0) — 같은 판을 다시 설치하지 않게
            try {
                val info = packageManager.getPackageArchiveInfo(file.absolutePath, 0)
                if (info != null) {
                    @Suppress("DEPRECATION")
                    val newCode = if (android.os.Build.VERSION.SDK_INT >= 28) info.longVersionCode else info.versionCode.toLong()
                    @Suppress("DEPRECATION")
                    val cur = try {
                        val pi = packageManager.getPackageInfo(packageName, 0)
                        if (android.os.Build.VERSION.SDK_INT >= 28) pi.longVersionCode else pi.versionCode.toLong()
                    } catch (t: Throwable) { 0L }
                    if (cur > 0L && newCode > 0L && newCode <= cur) {
                        bridge.onInstallResult(id, false, "이미 같은 버전 이상이 설치되어 있습니다")
                        return@runOnUiThread
                    }
                }
            } catch (t: Throwable) {
                // 버전을 읽지 못해도 설치 화면은 열어 둔다 (설치기가 최종 판정)
            }
            val uri = try {
                FileProvider.getUriForFile(this, "$packageName.photo", file)
            } catch (t: Throwable) {
                bridge.onInstallResult(id, false, t.message ?: "설치 파일을 열지 못했습니다")
                return@runOnUiThread
            }
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
            try {
                startActivity(Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, "application/vnd.android.package-archive")
                    addFlags(flags)
                })
                bridge.onInstallResult(id, true, "")
            } catch (t: Throwable) {
                // 기기에 따라 ACTION_VIEW 로 설치기가 열리지 않는다 — 예전 방식으로 한 번 더
                try {
                    @Suppress("DEPRECATION")
                    startActivity(Intent(Intent.ACTION_INSTALL_PACKAGE).apply {
                        data = uri
                        addFlags(flags)
                    })
                    bridge.onInstallResult(id, true, "")
                } catch (t2: Throwable) {
                    bridge.onInstallResult(id, false, t2.message ?: "설치 화면을 열지 못했습니다")
                }
            }
        }
    }

    private fun displayName(uri: Uri): String? {
        return try {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) else null
            }
        } catch (t: Throwable) {
            null
        }
    }

    override fun onResume() {
        super.onResume()
        // 앱이 다시 앞으로 나왔다 — 구글 토큰 교환이 이때를 기다린다(Custom Tab 을 닫고 돌아왔을 때).
        GoogleAuth.onAppForeground()
    }

    override fun onPause() {
        GoogleAuth.onAppBackground()
        super.onPause()
    }

    override fun onDestroy() {
        try {
            photoPrep.shutdownNow()
        } catch (t: Throwable) {
            // 무시
        }
        try {
            ocrReader?.close()
        } catch (t: Throwable) {
            // 무시
        }
        try {
            webView.removeJavascriptInterface("NurungjiBridge")
            webView.stopLoading()
            webView.destroy()
        } catch (t: Throwable) {
            // 무시
        }
        super.onDestroy()
    }
}
