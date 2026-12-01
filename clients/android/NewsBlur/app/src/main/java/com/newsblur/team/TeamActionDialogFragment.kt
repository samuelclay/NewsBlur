package com.newsblur.team

import android.app.Dialog
import android.content.Context
import android.graphics.Typeface
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.core.widget.doAfterTextChanged
import androidx.fragment.app.DialogFragment
import androidx.fragment.app.FragmentManager
import androidx.lifecycle.lifecycleScope
import com.google.android.material.color.MaterialColors
import com.newsblur.R
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedUtils
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * TeamActionDialogFragment.kt: one change to the team's folders from the feed list's team menu (TeamMenus.kt), asked
 * and sent from one dialog: add a site to a team folder, create a subfolder, rename, move or delete a team folder, move
 * a team site between team folders or remove it from one, and the team folder settings that arrive later. The request
 * is TeamRequests.kt's. The dialog stays open while it is out, and a refusal shows the server's own words in it, where
 * the person asked. Afterwards the feed list is read again. The team and the folder are found again by path whenever
 * the dialog is drawn, so a folder a teammate deleted or stopped giving this person meanwhile closes it quietly.
 */
@AndroidEntryPoint
class TeamActionDialogFragment : DialogFragment() {
    @Inject
    lateinit var teamApi: TeamApi

    @Inject
    lateinit var syncServiceState: SyncServiceState

    enum class Action { ADD_SITE, ADD_FOLDER, RENAME_FOLDER, DELETE_FOLDER, MOVE_FOLDER, MOVE_SITE, REMOVE_SITE, FOLDER_SETTINGS }

    private lateinit var action: Action
    private var input: EditText? = null
    private var choices: List<TeamFolder> = emptyList()
    private var choiceGroup: RadioGroup? = null
    private var errorView: TextView? = null
    private var sending = false

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog {
        val arguments = requireArguments()
        action = Action.valueOf(arguments.getString(ARG_ACTION) ?: Action.FOLDER_SETTINGS.name)
        val path = arguments.getStringArrayList(ARG_FOLDER_PATH).orEmpty()
        val team = TeamStateStore.peek(arguments.getLong(ARG_TEAM_ID))
        val folder = team?.folderAtPath(path)
        val context = requireContext()
        val builder = AlertDialog.Builder(requireActivity())
        if (team == null || folder == null) {
            // TeamActionDialogFragment.kt: the folder is no longer one of this person's team folders.
            dismissAllowingStateLoss()
            return builder.create()
        }

        val body = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        val padding = UIUtils.dp2px(context, 22)
        body.setPadding(padding, UIUtils.dp2px(context, 8), padding, 0)
        val feedTitle = arguments.getString(ARG_FEED_TITLE).orEmpty()
        when (action) {
            Action.ADD_SITE -> {
                builder.setTitle(R.string.team_menu_add_site)
                body.addView(makeInput(context, R.string.team_menu_site_address, "", InputType.TYPE_TEXT_VARIATION_URI))
            }
            Action.ADD_FOLDER -> {
                builder.setTitle(R.string.team_menu_add_folder)
                body.addView(makeInput(context, R.string.team_menu_folder_name, "", InputType.TYPE_TEXT_FLAG_CAP_SENTENCES))
            }
            Action.RENAME_FOLDER -> {
                builder.setTitle(R.string.team_menu_rename_folder)
                body.addView(
                    makeInput(
                        context,
                        R.string.team_menu_folder_name,
                        savedInstanceState?.getString(STATE_INPUT) ?: folder.title,
                        InputType.TYPE_TEXT_FLAG_CAP_SENTENCES,
                    ),
                )
            }
            Action.DELETE_FOLDER -> {
                builder.setTitle(folder.title)
                body.addView(makeText(context, getString(R.string.team_menu_really_delete)))
            }
            Action.REMOVE_SITE -> {
                builder.setTitle(feedTitle)
                // TeamActionDialogFragment.kt: the menu item's own words, then the question.
                body.addView(makeText(context, getString(R.string.team_menu_remove_from, folder.title)))
                body.addView(makeText(context, getString(R.string.team_menu_for_everyone)))
                body.addView(makeText(context, getString(R.string.team_menu_really_remove)))
            }
            Action.MOVE_FOLDER -> {
                builder.setTitle(R.string.team_menu_move_folder)
                val parentPath = folder.path.dropLast(1)
                choices = TeamMenus.destinations(team, moving = folder, forFolder = true)
                body.addView(makeChoices(context, team, choices, choices.indexOfFirst { it.path == parentPath }))
            }
            Action.MOVE_SITE -> {
                builder.setTitle(R.string.menu_choose_folders)
                body.addView(makeText(context, getString(R.string.team_menu_between_team_folders)))
                // TeamActionDialogFragment.kt: the folder the site is in stays in the tree, checked and not pressable,
                // so the folders inside it still read as its own.
                choices = TeamMenus.destinations(team)
                val current = choices.indexOfFirst { it.path == folder.path }
                body.addView(makeChoices(context, team, choices, current, disabled = current))
            }
            Action.FOLDER_SETTINGS -> {
                builder.setTitle(R.string.team_menu_folder_settings)
                body.addView(makeText(context, getString(R.string.team_menu_folder_settings_coming)))
                builder.setView(body)
                builder.setPositiveButton(android.R.string.ok, null)
                return builder.create()
            }
        }
        errorView =
            makeText(context, "").apply {
                visibility = View.GONE
                setTextColor(MaterialColors.getColor(context, R.attr.teamAccentTextColor, currentTextColor))
                setTypeface(typeface, Typeface.BOLD)
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        body.addView(errorView)
        builder.setView(body)
        builder.setPositiveButton(positiveLabel(folder), null)
        builder.setNegativeButton(android.R.string.cancel, null)
        return builder.create()
    }

    override fun onStart() {
        super.onStart()
        val dialog = dialog as? AlertDialog ?: return
        dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.setOnClickListener {
            if (action == Action.FOLDER_SETTINGS) dismiss() else send()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        input?.let { outState.putString(STATE_INPUT, it.text.toString()) }
    }

    private fun positiveLabel(folder: TeamFolder): String =
        when (action) {
            Action.ADD_SITE, Action.ADD_FOLDER, Action.RENAME_FOLDER, Action.MOVE_FOLDER, Action.MOVE_SITE ->
                getString(
                    R.string.team_menu_save,
                )
            Action.DELETE_FOLDER -> getString(R.string.team_menu_delete)
            Action.REMOVE_SITE -> getString(R.string.team_menu_remove)
            Action.FOLDER_SETTINGS -> getString(android.R.string.ok)
        }

    private fun send() {
        if (sending) return
        val arguments = requireArguments()
        val team = TeamStateStore.peek(arguments.getLong(ARG_TEAM_ID))
        val folder = team?.folderAtPath(arguments.getStringArrayList(ARG_FOLDER_PATH).orEmpty())
        if (team == null || folder == null) {
            dismissAllowingStateLoss()
            return
        }
        val typed = input?.text?.toString().orEmpty()
        val picked = choiceGroup?.checkedRadioButtonId?.takeIf { it >= 0 }?.let { choices.getOrNull(it) }
        val feedId = arguments.getString(ARG_FEED_ID).orEmpty()
        val stays =
            (action == Action.MOVE_FOLDER && picked?.path == folder.path.dropLast(1)) ||
                (action == Action.MOVE_SITE && picked?.path == folder.path)
        if (stays) {
            // TeamActionDialogFragment.kt: the folder it is already in was kept, so there is nothing to send.
            dismissAllowingStateLoss()
            return
        }
        val request =
            when (action) {
                Action.ADD_SITE -> if (typed.isBlank()) null else TeamRequests.addSite(team, folder, typed)
                Action.ADD_FOLDER -> if (typed.isBlank()) null else TeamRequests.createFolder(team, folder, typed)
                Action.RENAME_FOLDER -> if (typed.isBlank()) null else TeamRequests.renameFolder(team, folder, typed)
                Action.DELETE_FOLDER -> TeamRequests.deleteFolder(team, folder)
                Action.MOVE_FOLDER -> picked?.let { TeamRequests.moveFolder(team, folder, it) }
                Action.MOVE_SITE -> picked?.let { TeamRequests.moveSite(team, feedId, folder, it) }
                Action.REMOVE_SITE -> TeamRequests.removeSite(team, folder, feedId)
                Action.FOLDER_SETTINGS -> null
            } ?: return
        sending = true
        setButtonsEnabled(false)
        errorView?.visibility = View.GONE
        lifecycleScope.launch {
            val answer = teamApi.send(request)
            val outcome = TeamRequests.outcome(answer)
            sending = false
            if (outcome.reload) {
                // TeamActionDialogFragment.kt: the feed list is read again, which also takes away a folder or site that
                // is no longer this person's.
                syncServiceState.forceFeedsFolders()
                FeedUtils.triggerSync(requireContext().applicationContext)
            }
            if (outcome.ok) {
                dismissAllowingStateLoss()
                return@launch
            }
            setButtonsEnabled(true)
            errorView?.apply {
                text = outcome.message ?: getString(R.string.team_menu_refused)
                visibility = View.VISIBLE
            }
        }
    }

    private fun setButtonsEnabled(enabled: Boolean) {
        (dialog as? AlertDialog)?.getButton(AlertDialog.BUTTON_POSITIVE)?.isEnabled = enabled
    }

    private fun makeText(
        context: Context,
        text: String,
    ): TextView =
        TextView(context).apply {
            this.text = text
            textSize = 15f
            setPadding(0, UIUtils.dp2px(context, 6), 0, UIUtils.dp2px(context, 6))
        }

    private fun makeInput(
        context: Context,
        hint: Int,
        value: String,
        inputType: Int,
    ): EditText =
        EditText(context).apply {
            setHint(hint)
            setText(value)
            setSelection(text.length)
            isSingleLine = true
            this.inputType = InputType.TYPE_CLASS_TEXT or inputType
            imeOptions = EditorInfo.IME_ACTION_DONE
            // TeamActionDialogFragment.kt: a refusal answers what was sent, so it goes once the name is changed.
            doAfterTextChanged { if (!sending) errorView?.visibility = View.GONE }
            setOnEditorActionListener { _, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_DONE) send()
                actionId == EditorInfo.IME_ACTION_DONE
            }
            input = this
        }

    // TeamActionDialogFragment.kt: the team's own tree, the top level folder first under the team's name, each folder
    // indented under its parent.
    private fun makeChoices(
        context: Context,
        team: TeamState,
        folders: List<TeamFolder>,
        checked: Int,
        disabled: Int = -1,
    ): View {
        val group = RadioGroup(context)
        folders.forEachIndexed { index, folder ->
            val button =
                RadioButton(context).apply {
                    id = index
                    text = if (folder.root) team.teamName else folder.title
                    textSize = 15f
                    isEnabled = index != disabled
                    setPaddingRelative(UIUtils.dp2px(context, 6), 0, 0, 0)
                }
            val params = RadioGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            params.marginStart = UIUtils.dp2px(context, 18 * (folder.path.size - 1))
            group.addView(button, params)
        }
        if (checked >= 0) group.check(checked)
        choiceGroup = group
        return ScrollView(context).apply {
            addView(group)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
    }

    companion object {
        private const val ARG_ACTION = "team_action"
        private const val ARG_TEAM_ID = "team_id"
        private const val ARG_FOLDER_PATH = "team_folder_path"
        private const val ARG_FEED_ID = "feed_id"
        private const val ARG_FEED_TITLE = "feed_title"
        private const val STATE_INPUT = "input"
        private const val TAG = "team_action"

        /** Opens the dialog for an action on a team folder, by its path of titles from the top level down. */
        @JvmStatic
        fun show(
            manager: FragmentManager,
            action: Action,
            teamId: Long,
            folderPath: List<String>,
            feedId: String? = null,
            feedTitle: String? = null,
        ) {
            TeamActionDialogFragment()
                .apply {
                    arguments =
                        Bundle().apply {
                            putString(ARG_ACTION, action.name)
                            putLong(ARG_TEAM_ID, teamId)
                            putStringArrayList(ARG_FOLDER_PATH, ArrayList(folderPath))
                            putString(ARG_FEED_ID, feedId)
                            putString(ARG_FEED_TITLE, feedTitle)
                        }
                }.show(manager, TAG)
        }
    }
}
