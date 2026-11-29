package org.cafekifon.app

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.webkit.CookieManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.util.Base64
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.security.SecureRandom
import java.util.zip.ZipInputStream

class MainActivity : Activity() {
    private lateinit var webView: WebView
    private lateinit var progressBar: ProgressBar
    private lateinit var statusText: TextView
    private var fileChooserCallback: ValueCallback<Array<Uri>>? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        createContentView()
        startLocalApplication()
    }

    private fun createContentView() {
        val container = FrameLayout(this)
        webView = WebView(this)
        progressBar = ProgressBar(this)
        statusText = TextView(this).apply {
            text = "Démarrage de Café Kifon…"
            gravity = Gravity.CENTER
            visibility = View.GONE
        }
        container.addView(
            webView,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            ),
        )
        container.addView(
            progressBar,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER,
            ),
        )
        container.addView(
            statusText,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER,
            ),
        )
        setContentView(container)

        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.settings.allowFileAccess = false
        webView.settings.allowContentAccess = true
        CookieManager.getInstance().setAcceptCookie(true)
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(
                view: WebView,
                request: WebResourceRequest,
            ): Boolean {
                val host = request.url.host
                return host != "127.0.0.1" && host != "localhost"
            }
        }
        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams,
            ): Boolean {
                this@MainActivity.fileChooserCallback?.onReceiveValue(null)
                this@MainActivity.fileChooserCallback = filePathCallback
                return try {
                    val intent = fileChooserParams.createIntent().apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                    }
                    startActivityForResult(intent, FILE_CHOOSER_REQUEST)
                    true
                } catch (_: Exception) {
                    this@MainActivity.fileChooserCallback = null
                    filePathCallback.onReceiveValue(null)
                    false
                }
            }
        }
    }

    private fun startLocalApplication() {
        Thread {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }
                val projectDirectory = extractRuntime()
                val tokenBytes = ByteArray(32)
                SecureRandom().nextBytes(tokenBytes)
                val setupToken = Base64.encodeToString(
                    tokenBytes,
                    Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING,
                )
                val port = Python.getInstance()
                    .getModule("android_server")
                    .callAttr(
                        "start",
                        filesDir.absolutePath,
                        projectDirectory.absolutePath,
                        setupToken,
                    )
                    .toInt()
                runOnUiThread {
                    progressBar.visibility = View.GONE
                    webView.loadUrl(
                        "http://127.0.0.1:$port/accounts/initial-setup/?token=$setupToken",
                    )
                }
            } catch (error: Exception) {
                runOnUiThread {
                    progressBar.visibility = View.GONE
                    statusText.visibility = View.VISIBLE
                    statusText.text = "Impossible de démarrer l’application.\n${error.localizedMessage ?: error.javaClass.simpleName}"
                }
            }
        }.start()
    }

    private fun extractRuntime(): File {
        val version = packageManager.getPackageInfo(packageName, 0).versionCode
        val destination = File(filesDir, "django-runtime-$version")
        if (destination.isDirectory) return destination
        check(destination.mkdirs()) { "Impossible de créer le dossier de l’application." }

        val root = destination.canonicalFile
        assets.open("django-runtime.zip").use { asset ->
            ZipInputStream(asset).use { archive ->
                while (true) {
                    val entry = archive.nextEntry ?: break
                    val output = File(destination, entry.name).canonicalFile
                    check(output.toPath().startsWith(root.toPath())) {
                        "Archive de l’application invalide."
                    }
                    if (entry.isDirectory) {
                        check(output.isDirectory || output.mkdirs()) {
                            "Impossible d’extraire les fichiers de l’application."
                        }
                    } else {
                        check(output.parentFile?.isDirectory == true || output.parentFile?.mkdirs() == true) {
                            "Impossible de créer un dossier de l’application."
                        }
                        output.outputStream().use { archive.copyTo(it) }
                    }
                    archive.closeEntry()
                }
            }
        }
        return destination
    }

    @Deprecated("Deprecated in Android")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == FILE_CHOOSER_REQUEST) {
            val result = if (resultCode == RESULT_OK) {
                WebChromeClient.FileChooserParams.parseResult(resultCode, data)
            } else {
                null
            }
            fileChooserCallback?.onReceiveValue(result)
            fileChooserCallback = null
        }
    }

    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }

    companion object {
        private const val FILE_CHOOSER_REQUEST = 4102
    }
}
