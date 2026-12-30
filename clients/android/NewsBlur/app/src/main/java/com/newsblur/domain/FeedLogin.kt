package com.newsblur.domain

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

// FeedLogin.kt stays out of saved state, database rows and generated data-class toString methods.
class FeedLogin(
    val method: Method,
    val name: String = "",
    val secret: String = "",
) {
    enum class Method(val wireValue: String) {
        Basic("basic"),
        Bearer("bearer"),
        Cookie("cookie"),
        Header("header"),
    }

    val complete: Boolean
        get() = when (method) {
            Method.Basic -> name.isNotBlank() && ':' !in name
            Method.Header -> name.isNotBlank() && secret.isNotBlank()
            else -> secret.isNotBlank()
        }

    companion object {
        private val userInfo = Regex("""^(?:[\w+.-]+:)?[/\\]*[^/?#\s@]+@""")

        fun hasUserInfo(address: String) = userInfo.containsMatchIn(address.trim())

        // Match apps/reader/feed_auth.py's split_url only after the server confirms a login challenge.
        fun challengedAddress(address: String): String? {
            val candidate = when {
                address.startsWith("//") -> "https:$address"
                "://" !in address -> "https://$address"
                else -> address
            }.substringBefore('#')
            return candidate.takeIf(::supports)
        }

        fun supports(address: String): Boolean =
            address.startsWith("https://", ignoreCase = true) &&
                !hasUserInfo(address) &&
                address.none { it.isWhitespace() || it == '\\' || it == '#' } &&
                address.toHttpUrlOrNull()?.isHttps == true
    }
}
