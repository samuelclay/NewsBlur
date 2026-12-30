package com.newsblur.team

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R
import com.newsblur.team.TeamPersonalEmailSource.Sending

/** The colors of the place that draws the line, from its own theme palette (compose/SettingsScreen.kt settingsPalette). */
data class TeamPersonalEmailColors(
    val text: Color,
    val secondary: Color,
    val border: Color,
    val field: Color,
    val accent: Color,
    val destructive: Color,
)

/** What the line does when pressed or typed in: each goes to the holder (TeamPersonalEmailSource.kt). */
class TeamPersonalEmailActions(
    val draft: (String) -> Unit = {},
    val add: () -> Unit = {},
    val sendAgain: () -> Unit = {},
    val edit: (Boolean) -> Unit = {},
    val askRemove: () -> Unit = {},
    val confirmRemove: () -> Unit = {},
    val cancelRemove: () -> Unit = {},
)

/**
 * TeamPersonalEmailSettings.kt: the personal email line (TeamPersonalEmail.kt) under the "Personal email" row of
 * Settings' Account section, as iOS draws it in Preferences: the same holder's view the team dialog's Members tab draws
 * (TeamPersonalEmailViews.kt), in Settings' own colors. The field has an email keyboard, no capitals and no corrections,
 * and Send on the keyboard adds; Remove asks first, in place.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TeamPersonalEmailSettingsBody(
    view: TeamPersonalEmailSource.View,
    colors: TeamPersonalEmailColors,
    actions: TeamPersonalEmailActions,
    modifier: Modifier = Modifier,
) {
    val shown = view.shown
    val busy = view.sending != null
    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        shown.hint?.let { Text(it, color = colors.secondary, style = MaterialTheme.typography.bodySmall) }
        shown.address?.let {
            SelectionContainer {
                Text(it, color = colors.text, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyLarge)
            }
        }
        for (line in shown.lines) Text(saying(line), color = colors.text, style = MaterialTheme.typography.bodyMedium)
        if (shown.field) {
            val label = stringResource(R.string.team_personal_email)
            BasicTextField(
                value = view.draft,
                onValueChange = actions.draft,
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .background(colors.field, RoundedCornerShape(8.dp))
                        .border(1.dp, colors.border, RoundedCornerShape(8.dp))
                        .padding(12.dp)
                        .semantics { contentDescription = label },
                enabled = !busy,
                singleLine = true,
                textStyle = TextStyle(color = colors.text, fontSize = 16.sp),
                cursorBrush = SolidColor(colors.text),
                keyboardOptions =
                    KeyboardOptions(
                        capitalization = KeyboardCapitalization.None,
                        autoCorrectEnabled = false,
                        keyboardType = KeyboardType.Email,
                        imeAction = ImeAction.Send,
                    ),
                keyboardActions = KeyboardActions(onSend = { actions.add() }),
                decorationBox = { inner ->
                    if (view.draft.isEmpty()) Text(label, color = colors.secondary, fontSize = 16.sp)
                    inner()
                },
            )
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            if (shown.field) {
                val adding = if (view.sending == Sending.ADD) R.string.team_sending else R.string.team_security_add
                val typed = TeamPersonalEmail.add(view.draft) != null
                Action(stringResource(adding), colors.accent, !busy && typed, bold = true) { actions.add() }
                if (shown.cancel) Action(stringResource(R.string.team_cancel), colors.text, !busy) { actions.edit(false) }
            }
            if (shown.sendAgain != null) {
                val again = if (view.sending == Sending.AGAIN) R.string.team_sending else R.string.team_personal_email_send_again
                Action(stringResource(again), colors.text, !busy) { actions.sendAgain() }
            }
            if (shown.change) Action(stringResource(R.string.team_security_change), colors.text, !busy) { actions.edit(true) }
            if (shown.remove) {
                val remove = if (view.sending == Sending.REMOVE) R.string.team_channels_removing else R.string.team_remove
                Action(stringResource(remove), colors.destructive, !busy && !view.askingRemove) { actions.askRemove() }
            }
            if (shown.otherAddress) Action(stringResource(R.string.team_personal_email_other), colors.accent, !busy) { actions.edit(true) }
        }
        if (view.askingRemove) {
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .background(colors.field, RoundedCornerShape(8.dp))
                        .border(1.dp, colors.border, RoundedCornerShape(8.dp))
                        .padding(12.dp),
            ) {
                Text(
                    stringResource(R.string.team_personal_email_remove_question),
                    color = colors.text,
                    style = MaterialTheme.typography.bodyMedium,
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    Action(stringResource(R.string.team_remove), colors.destructive, !busy, bold = true) { actions.confirmRemove() }
                    Action(stringResource(R.string.team_cancel), colors.text, !busy) { actions.cancelRemove() }
                }
            }
        }
        view.refusal?.let {
            Text(
                it.message ?: stringResource(R.string.team_menu_refused),
                color = colors.destructive,
                fontWeight = FontWeight.SemiBold,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
    }
}

@Composable
private fun Action(
    label: String,
    color: Color,
    enabled: Boolean,
    bold: Boolean = false,
    onClick: () -> Unit,
) {
    TextButton(onClick = onClick, enabled = enabled) {
        Text(
            label,
            color = if (enabled) color else color.copy(alpha = 0.5f),
            fontWeight = if (bold) FontWeight.Bold else FontWeight.Medium,
        )
    }
}

// TeamPersonalEmailSettings.kt: a line of the personal email: the server's sentence as sent, or the app's own with the
// address in bold.
@Composable
private fun saying(line: TeamPersonalEmail.Saying): AnnotatedString =
    when (line) {
        is TeamPersonalEmail.Saying.Server -> AnnotatedString(line.message)
        is TeamPersonalEmail.Saying.Waiting -> bolded(stringResource(R.string.team_personal_email_waiting, MARKER), line.email)
        is TeamPersonalEmail.Saying.Stays -> bolded(stringResource(R.string.team_personal_email_stays, MARKER), line.email)
    }

private const val MARKER = "\u0001"

private fun bolded(
    template: String,
    value: String,
): AnnotatedString =
    buildAnnotatedString {
        val at = template.indexOf(MARKER)
        if (at < 0) {
            append(template)
            return@buildAnnotatedString
        }
        append(template.substring(0, at))
        pushStyle(SpanStyle(fontWeight = FontWeight.SemiBold))
        append(value)
        pop()
        append(template.substring(at + MARKER.length))
    }
