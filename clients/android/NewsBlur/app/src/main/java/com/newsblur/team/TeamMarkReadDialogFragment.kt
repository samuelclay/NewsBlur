package com.newsblur.team

import android.app.Dialog
import android.os.Bundle
import androidx.appcompat.app.AlertDialog
import androidx.core.os.BundleCompat
import androidx.fragment.app.DialogFragment
import com.newsblur.R
import com.newsblur.util.FeedUtils
import com.newsblur.util.ReadingAction
import com.newsblur.util.ReadingActionListener
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * TeamMarkReadDialogFragment.kt: asks before a mark as read that reaches teammates, with the web's question (who it
 * reaches, that it can be undone for 7 days, TeamText.kt markQuestion). It is the only question such a mark asks,
 * whatever the reader's own confirmation preference, as on the web.
 */
@AndroidEntryPoint
class TeamMarkReadDialogFragment : DialogFragment() {
    @Inject
    lateinit var feedUtils: FeedUtils

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog {
        val arguments = requireArguments()
        val action = BundleCompat.getSerializable(arguments, ARG_ACTION, ReadingAction::class.java)
        return AlertDialog
            .Builder(requireActivity())
            .setMessage(arguments.getCharSequence(ARG_QUESTION))
            .setPositiveButton(R.string.menu_mark_story_as_read) { _, _ ->
                if (action != null) feedUtils.doAction(action, requireContext())
                val host = activity
                if (arguments.getBoolean(ARG_NOTIFY_HOST) && host is ReadingActionListener) host.onReadingActionCompleted()
            }.setNegativeButton(android.R.string.cancel, null)
            .create()
    }

    companion object {
        private const val ARG_ACTION = "reading_action"
        private const val ARG_QUESTION = "question"
        private const val ARG_NOTIFY_HOST = "notify_host"

        @JvmStatic
        fun newInstance(
            action: ReadingAction,
            question: CharSequence,
            notifyHost: Boolean,
        ): TeamMarkReadDialogFragment =
            TeamMarkReadDialogFragment().apply {
                arguments =
                    Bundle().apply {
                        putSerializable(ARG_ACTION, action)
                        putCharSequence(ARG_QUESTION, question)
                        putBoolean(ARG_NOTIFY_HOST, notifyHost)
                    }
            }
    }
}
