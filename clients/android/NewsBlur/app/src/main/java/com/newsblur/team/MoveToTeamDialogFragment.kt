package com.newsblur.team

import android.app.Dialog
import android.content.Context
import android.graphics.Typeface
import android.os.Bundle
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.RadioButton
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.DialogFragment
import androidx.fragment.app.FragmentManager
import androidx.lifecycle.lifecycleScope
import com.google.android.material.color.MaterialColors
import com.newsblur.R
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedUtils
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * MoveToTeamDialogFragment.kt: the Move to team sheet, the web's reader_move_to_team.js, opened from an editor's own
 * folder or site menu (TeamMenus.kt). The folder leaves the person's own feed list and becomes a team folder with the
 * same sites, or the site leaves their own folders for a team folder; newsletters and briefing feeds stay their own.
 * The sheet asks the server what would happen to each site for the destination picked (TeamRequests.kt
 * moveToTeamPreview), shows it, and moves only when its button is pressed, and only on a preview of exactly what the
 * button sends (MoveToTeamPreview.kt canMove). Cancel leaves everything as it was.
 */
@AndroidEntryPoint
class MoveToTeamDialogFragment : DialogFragment() {
    @Inject
    lateinit var teamApi: TeamApi

    @Inject
    lateinit var syncServiceState: SyncServiceState

    private var folderPath: List<String>? = null
    private var feedId: String? = null
    private var name = ""
    private var destinations: List<TeamFolder> = emptyList()
    private var newChosen = false
    private var pickedIndex = 0
    private var newTitle = ""
    private var preview: MoveToTeamPreview? = null
    private var previewedParams: List<Pair<String, String>>? = null
    private var previewSequence = 0
    private var loading = false
    private var moving = false
    private var error: String? = null
    private var titleJob: Job? = null

    private lateinit var newChoice: RadioButton
    private lateinit var newInput: EditText
    private lateinit var existingChoice: RadioButton
    private lateinit var folderList: LinearLayout
    private lateinit var siteList: LinearLayout
    private lateinit var problemView: TextView

    private val isFolder get() = folderPath != null

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog {
        val arguments = requireArguments()
        folderPath = arguments.getStringArrayList(ARG_FOLDER_PATH)
        feedId = arguments.getString(ARG_FEED_ID)
        val team = team()
        val builder = AlertDialog.Builder(requireActivity())
        if (team == null) {
            dismissAllowingStateLoss()
            return builder.create()
        }
        name = folderPath?.lastOrNull() ?: arguments.getString(ARG_FEED_TITLE).orEmpty()
        // MoveToTeamDialogFragment.kt: a team with no folders yet has a top level folder without an id, which a site
        // can go into but a folder can't join.
        destinations = TeamMenus.destinations(team, forFolder = isFolder)
        newChosen = savedInstanceState?.getBoolean(STATE_NEW) ?: (isFolder || destinations.isEmpty())
        newTitle = savedInstanceState?.getString(STATE_TITLE) ?: if (isFolder) name else ""
        pickedIndex = savedInstanceState?.getInt(STATE_PICKED) ?: 0

        val context = requireContext()
        val body = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        val padding = UIUtils.dp2px(context, 22)
        body.setPadding(padding, UIUtils.dp2px(context, 6), padding, UIUtils.dp2px(context, 6))
        body.addView(text(context, getString(if (isFolder) R.string.team_move_intro_folder else R.string.team_move_intro_site, name), 14f))
        body.addView(label(context, R.string.team_move_into))

        newChoice = RadioButton(context).apply { text = getString(R.string.team_move_new_folder) }
        val newDetail =
            text(context, getString(R.string.team_move_new_folder_detail, team.teamName), 13f).apply {
                setPaddingRelative(UIUtils.dp2px(context, 32), 0, 0, 0)
            }
        newInput =
            EditText(context).apply {
                setText(newTitle)
                setHint(R.string.team_menu_folder_name)
                contentDescription = getString(R.string.team_menu_folder_name)
                isSingleLine = true
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                addTextChangedListener(
                    object : TextWatcher {
                        override fun beforeTextChanged(
                            s: CharSequence?,
                            start: Int,
                            count: Int,
                            after: Int,
                        ) = Unit

                        override fun onTextChanged(
                            s: CharSequence?,
                            start: Int,
                            before: Int,
                            count: Int,
                        ) = Unit

                        override fun afterTextChanged(s: Editable?) = titleChanged(s?.toString().orEmpty())
                    },
                )
            }
        val newGroup = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        newGroup.addView(newChoice)
        newGroup.addView(newDetail)
        newGroup.addView(newInput, indented(context))

        existingChoice = RadioButton(context).apply { text = getString(R.string.team_move_existing_folder) }
        folderList = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        destinations.forEachIndexed { index, folder ->
            val button =
                RadioButton(context).apply {
                    text = if (folder.root) team.teamName else folder.title
                    setOnClickListener { choose(new = false, index = index) }
                }
            val params = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            params.marginStart = UIUtils.dp2px(context, 32 + 18 * (folder.path.size - 1))
            folderList.addView(button, params)
        }
        val existingGroup = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        existingGroup.addView(existingChoice)
        existingGroup.addView(folderList)
        newChoice.setOnClickListener { choose(new = true, index = pickedIndex) }
        existingChoice.setOnClickListener { choose(new = false, index = pickedIndex) }
        // MoveToTeamDialogFragment.kt: a folder is offered a new team folder first, a site the team's folders first.
        if (isFolder) {
            body.addView(newGroup)
            if (destinations.isNotEmpty()) body.addView(existingGroup)
        } else {
            if (destinations.isNotEmpty()) body.addView(existingGroup)
            body.addView(newGroup)
        }

        body.addView(label(context, if (isFolder) R.string.team_move_its_sites else R.string.team_move_the_site))
        siteList = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        body.addView(siteList)
        if (isFolder) body.addView(text(context, getString(R.string.team_move_private_note), 13f))
        problemView =
            text(context, "", 14f).apply {
                setTextColor(MaterialColors.getColor(context, R.attr.teamAccentTextColor, currentTextColor))
                setTypeface(typeface, Typeface.BOLD)
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        body.addView(problemView)

        builder.setTitle(R.string.team_menu_move_to_team)
        builder.setView(ScrollView(context).apply { addView(body) })
        builder.setPositiveButton(R.string.team_menu_move_to_team, null)
        builder.setNegativeButton(android.R.string.cancel, null)
        return builder.create()
    }

    override fun onStart() {
        super.onStart()
        (dialog as? AlertDialog)?.getButton(AlertDialog.BUTTON_POSITIVE)?.setOnClickListener { move() }
        render()
        if (preview == null && !loading) loadPreview()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(STATE_NEW, newChosen)
        outState.putString(STATE_TITLE, newTitle)
        outState.putInt(STATE_PICKED, pickedIndex)
    }

    private fun destination(): TeamRequests.Destination? =
        if (newChosen) {
            TeamRequests.Destination.New(newTitle)
        } else {
            destinations.getOrNull(pickedIndex)?.let { TeamRequests.Destination.Existing(it) }
        }

    // MoveToTeamDialogFragment.kt: the team the sheet was opened for, or null once a sync made the person's team
    // another one (TeamStateStore.kt), when the sheet closes rather than move anything to a team it doesn't name.
    private fun team(): TeamState? = TeamStateStore.peek(requireArguments().getLong(ARG_TEAM_ID))

    private fun teamOrClose(): TeamState? = team() ?: null.also { dismissAllowingStateLoss() }

    private fun params(): List<Pair<String, String>>? {
        val team = team() ?: return null
        val destination = destination() ?: return null
        return TeamRequests.moveToTeamParams(team, folderPath, feedId, destination)
    }

    private fun choose(
        new: Boolean,
        index: Int,
    ) {
        if (new == newChosen && index == pickedIndex && preview != null) return
        newChosen = new
        pickedIndex = index
        render()
        loadPreview()
        if (new) newInput.requestFocus()
    }

    // MoveToTeamDialogFragment.kt: the preview on screen no longer describes the name being typed, so it is let go at
    // once, and an answer to a preview asked for earlier is dropped. A new one is asked for once typing pauses.
    private fun titleChanged(title: String) {
        if (title == newTitle) return
        newTitle = title
        preview = null
        previewedParams = null
        previewSequence += 1
        render()
        titleJob?.cancel()
        titleJob =
            lifecycleScope.launch {
                delay(TITLE_PAUSE_MILLIS)
                loadPreview()
            }
    }

    private fun loadPreview() {
        val team = teamOrClose() ?: return
        val destination = destination() ?: return
        val sequence = ++previewSequence
        val params = TeamRequests.moveToTeamParams(team, folderPath, feedId, destination)
        loading = true
        error = null
        render()
        lifecycleScope.launch {
            val answer = teamApi.send(TeamRequests.moveToTeamPreview(team, folderPath, feedId, destination))
            if (sequence != previewSequence) return@launch
            loading = false
            val parsed = if (answer.ok) MoveToTeamPreview.parse(answer.body) else null
            preview = parsed
            previewedParams = if (parsed != null) params else null
            if (parsed == null) error = answer.message ?: getString(R.string.team_menu_refused)
            render()
        }
    }

    private fun canMove(): Boolean =
        MoveToTeamPreview.canMove(
            preview = preview,
            previewMatchesChoice = previewedParams != null && previewedParams == params(),
            busy = moving || loading,
            newTitle = if (newChosen) newTitle else null,
            isFolder = isFolder,
        )

    private fun move() {
        if (!canMove()) return
        val team = teamOrClose() ?: return
        val destination = destination() ?: return
        moving = true
        error = null
        render()
        lifecycleScope.launch {
            val answer = teamApi.send(TeamRequests.moveToTeam(team, folderPath, feedId, destination))
            moving = false
            val outcome = TeamRequests.outcome(answer)
            if (outcome.reload) {
                syncServiceState.forceFeedsFolders()
                FeedUtils.triggerSync(requireContext().applicationContext)
            }
            if (outcome.ok) {
                dismissAllowingStateLoss()
                return@launch
            }
            error = outcome.message ?: getString(R.string.team_menu_refused)
            render()
        }
    }

    private fun render() {
        if (!::siteList.isInitialized) return
        val context = requireContext()
        newChoice.isChecked = newChosen
        existingChoice.isChecked = !newChosen
        newInput.visibility = if (newChosen) View.VISIBLE else View.GONE
        for (index in 0 until folderList.childCount) {
            (folderList.getChildAt(index) as? RadioButton)?.isChecked = !newChosen && index == pickedIndex
        }
        folderList.visibility = if (newChosen) View.GONE else View.VISIBLE

        siteList.removeAllViews()
        val current = preview
        if (current == null) {
            if (loading) siteList.addView(ProgressBar(context).apply { isIndeterminate = true })
        } else {
            for (site in current.sites) siteList.addView(siteRow(context, site))
        }
        val problem = error ?: current?.problem
        problemView.text = problem.orEmpty()
        problemView.visibility = if (problem == null) View.GONE else View.VISIBLE
        (dialog as? AlertDialog)?.getButton(AlertDialog.BUTTON_POSITIVE)?.apply {
            isEnabled = canMove()
            text = getString(if (moving) R.string.team_move_moving else R.string.team_menu_move_to_team)
        }
    }

    private fun siteRow(
        context: Context,
        site: MoveToTeamPreview.Site,
    ): View {
        val row = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        row.setPadding(0, UIUtils.dp2px(context, 6), 0, UIUtils.dp2px(context, 6))
        row.addView(text(context, site.title, 15f).apply { setTypeface(typeface, Typeface.BOLD) })
        val status =
            when (val status = site.status) {
                MoveToTeamPreview.Status.Moves -> getString(R.string.team_move_moves)
                is MoveToTeamPreview.Status.AlreadyIn ->
                    status.folder?.let { getString(R.string.team_move_already_in, it) } ?: getString(R.string.team_move_already_in_team)
                is MoveToTeamPreview.Status.StaysPrivate -> getString(R.string.team_move_stays_private)
            }
        row.addView(
            text(context, status, 13f).apply {
                setTextColor(MaterialColors.getColor(context, R.attr.teamAccentTextColor, currentTextColor))
            },
        )
        (site.status as? MoveToTeamPreview.Status.StaysPrivate)?.message?.let { row.addView(text(context, it, 12f)) }
        if (site.alsoLeaves.isNotEmpty()) {
            row.addView(text(context, getString(R.string.team_move_also_leaves, TeamText(context).names(site.alsoLeaves)), 12f))
        }
        return row
    }

    private fun label(
        context: Context,
        text: Int,
    ): TextView =
        text(context, getString(text), 13f).apply {
            setTypeface(typeface, Typeface.BOLD)
            setPadding(0, UIUtils.dp2px(context, 12), 0, UIUtils.dp2px(context, 2))
        }

    private fun text(
        context: Context,
        text: String,
        size: Float,
    ): TextView =
        TextView(context).apply {
            this.text = text
            textSize = size
            setPadding(0, UIUtils.dp2px(context, 2), 0, UIUtils.dp2px(context, 2))
        }

    private fun indented(context: Context) =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            marginStart = UIUtils.dp2px(context, 32)
        }

    companion object {
        private const val ARG_TEAM_ID = "team_id"
        private const val ARG_FOLDER_PATH = "folder_path"
        private const val ARG_FEED_ID = "feed_id"
        private const val ARG_FEED_TITLE = "feed_title"
        private const val STATE_NEW = "new"
        private const val STATE_TITLE = "title"
        private const val STATE_PICKED = "picked"
        private const val TITLE_PAUSE_MILLIS = 350L
        private const val TAG = "move_to_team"

        /** Opens the sheet for one of the person's own folders, by its path of titles from their top level down. */
        @JvmStatic
        fun showForFolder(
            manager: FragmentManager,
            teamId: Long,
            folderPath: List<String>,
        ) {
            MoveToTeamDialogFragment()
                .apply {
                    arguments =
                        Bundle().apply {
                            putLong(ARG_TEAM_ID, teamId)
                            putStringArrayList(ARG_FOLDER_PATH, ArrayList(folderPath))
                        }
                }.show(manager, TAG)
        }

        /** Opens the sheet for one of the person's own sites. */
        @JvmStatic
        fun showForSite(
            manager: FragmentManager,
            teamId: Long,
            feedId: String,
            feedTitle: String?,
        ) {
            MoveToTeamDialogFragment()
                .apply {
                    arguments =
                        Bundle().apply {
                            putLong(ARG_TEAM_ID, teamId)
                            putString(ARG_FEED_ID, feedId)
                            putString(ARG_FEED_TITLE, feedTitle)
                        }
                }.show(manager, TAG)
        }
    }
}
