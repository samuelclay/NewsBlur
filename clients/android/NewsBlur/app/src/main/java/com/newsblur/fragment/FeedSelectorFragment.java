package com.newsblur.fragment;

import android.os.Bundle;
import androidx.fragment.app.Fragment;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import com.newsblur.R;
import com.newsblur.util.PrefConstants.ThemeValue;
import com.newsblur.view.StateToggleButton;
import com.newsblur.view.StateToggleButton.StateChangedListener;
import com.newsblur.util.StateFilter;

public class FeedSelectorFragment extends Fragment implements StateChangedListener {

    private StateToggleButton button;

    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container, Bundle savedInstanceState) {
        final View v = inflater.inflate(R.layout.fragment_intelligenceselector, null);
        button = v.findViewById(R.id.fragment_intelligence_statebutton);
        button.setStateListener(this);
        return v;
    }

    @Override
    public void changedState(StateFilter state) {
        ((StateChangedListener) getActivity()).changedState(state);
    }

    public void setState(StateFilter state) {
        button.setState(state);
    }

    public void applyTheme(ThemeValue theme) {
        if (button != null && theme != null) {
            button.setTheme(theme);
        }
    }

    public View getAnchorView(StateFilter state) {
        return button != null && state != null ? button.buttonForState(state) : button;
    }
}
