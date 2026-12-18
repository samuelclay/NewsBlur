package com.newsblur.activity

import com.newsblur.BuildConfig
import com.newsblur.util.AppIconAppearanceMode
import com.newsblur.util.AppIconFlavor
import com.newsblur.util.AppIconManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

class AppIconManifestTest {
    @Test
    fun appIconLauncherAliases_matchCatalog() {
        val launcherAliases = mutableMapOf<String, Element>()

        val manifests = mutableListOf(parseManifest())
        if (BuildConfig.BUILD_TYPE == "alpha") {
            manifests += parseXml("app/src/alpha/AndroidManifest.xml")
        }
        for (manifest in manifests) {
            val aliases = manifest.getElementsByTagName("activity-alias")
            for (index in 0 until aliases.length) {
                val alias = aliases.item(index) as? Element ?: continue
                if (alias.hasMainLauncherIntent()) {
                    launcherAliases[alias.getAttribute("android:name")] = alias
                }
            }
        }

        assertEquals(AppIconManager.flavors.size * AppIconAppearanceMode.entries.size, launcherAliases.size)

        AppIconManager.flavors.forEach { flavor ->
            AppIconAppearanceMode.entries.forEach { mode ->
                val aliasName = flavor.aliasSuffix + mode.componentSuffix
                val alias = launcherAliases[aliasName]
                assertNotNull("Missing launcher alias for ${flavor.id} $mode", alias)
                alias!!
                assertEquals(".activity.InitActivity", alias.getAttribute("android:targetActivity"))
                assertEquals("@mipmap/app_icon_${resourceName(flavor, mode)}", alias.getAttribute("android:icon"))
                val enabled = alias.getAttribute("android:enabled").replace(
                    "\${defaultLauncherEnabled}",
                    (BuildConfig.BUILD_TYPE != "alpha").toString(),
                )
                assertEquals(expectedEnabled(flavor, mode), enabled)
                assertEquals("@string/app_name", alias.getAttribute("android:label"))
            }
        }
    }

    @Test
    fun appIconAdaptiveIcons_useInsetForegrounds() {
        val alphaInset = parseXml("app/src/main/res/drawable/app_icon_alpha_foreground.xml").getAttribute("android:inset")
        assertEquals("18dp", alphaInset)
        AppIconManager.flavors.forEach { flavor ->
            AppIconAppearanceMode.entries.forEach { mode ->
                val resourceName = resourceName(flavor, mode)
                val adaptiveIcon = parseXml("app/src/main/res/mipmap-anydpi/app_icon_$resourceName.xml")
                val foreground = adaptiveIcon.getElementsByTagName("foreground").item(0) as Element
                val background = adaptiveIcon.getElementsByTagName("background").item(0) as Element

                val isAlpha = flavor.id == "alpha"
                val foregroundName = if (isAlpha) "alpha" else resourceName
                val backgroundRes = "@drawable/app_icon_${foregroundName}_field"
                assertEquals(backgroundRes, background.getAttribute("android:drawable"))
                assertEquals("@drawable/app_icon_${foregroundName}_foreground", foreground.getAttribute("android:drawable"))

                val foregroundDrawable = parseXml("app/src/main/res/drawable/app_icon_${foregroundName}_foreground.xml")
                assertEquals("inset", foregroundDrawable.tagName)
                val expectedInset = if (isAlpha || flavor.id == "sunrise-gold") alphaInset else "8dp"
                assertEquals(resourceName, expectedInset, foregroundDrawable.getAttribute("android:inset"))
                assertEquals("@drawable/app_icon_${foregroundName}_rays", foregroundDrawable.getAttribute("android:drawable"))
            }
        }
    }

    private fun resourceName(
        flavor: AppIconFlavor,
        mode: AppIconAppearanceMode,
    ): String {
        val flavorResourceName = flavor.id.replace("-", "_")
        val modeSuffix =
            when (mode) {
                AppIconAppearanceMode.AUTO -> ""
                AppIconAppearanceMode.LIGHT -> "_light"
                AppIconAppearanceMode.DARK -> "_dark"
            }
        return "$flavorResourceName$modeSuffix"
    }

    private fun expectedEnabled(
        flavor: AppIconFlavor,
        mode: AppIconAppearanceMode,
    ): String =
        if (flavor == AppIconManager.defaultFlavor && mode == AppIconAppearanceMode.AUTO) {
            "true"
        } else {
            "false"
        }

    private fun parseManifest(): Element {
        val manifestFile =
            sequenceOf(
                File("app/src/main/AndroidManifest.xml"),
                File("src/main/AndroidManifest.xml"),
            ).firstOrNull(File::exists)

        val resolvedManifestFile = manifestFile ?: error("Could not locate app AndroidManifest.xml")
        return parseXml(resolvedManifestFile.path)
    }

    private fun parseXml(path: String): Element {
        val file =
            sequenceOf(
                File(path),
                File(path.removePrefix("app/")),
            ).firstOrNull(File::exists)

        val resolvedFile = file ?: error("Could not locate $path")
        return DocumentBuilderFactory
            .newInstance()
            .newDocumentBuilder()
            .parse(resolvedFile)
            .documentElement
    }

    private fun Element.hasMainLauncherIntent(): Boolean {
        val intentFilters = getElementsByTagName("intent-filter")
        for (filterIndex in 0 until intentFilters.length) {
            val filter = intentFilters.item(filterIndex) as? Element ?: continue
            val hasMainAction = filter.hasChildWithAttribute("action", "android:name", "android.intent.action.MAIN")
            val hasLauncherCategory =
                filter.hasChildWithAttribute("category", "android:name", "android.intent.category.LAUNCHER")
            if (hasMainAction && hasLauncherCategory) return true
        }
        return false
    }

    private fun Element.hasChildWithAttribute(
        tagName: String,
        attributeName: String,
        attributeValue: String,
    ): Boolean {
        val children = getElementsByTagName(tagName)
        for (index in 0 until children.length) {
            val child = children.item(index) as? Element ?: continue
            if (child.getAttribute(attributeName) == attributeValue) return true
        }
        return false
    }
}
