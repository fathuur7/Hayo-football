package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.view.View;
import android.widget.AdapterView;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import org.json.JSONObject;

public class BannerEditor {
    public static BannerEditor current;

    public String selectedBanner = "original";
    public String originalBanner = "original";

    public BannerEditor(JSONObject player) {
        current = this;
        String ctl = player.optString("card_type_label", player.optString("card_type", ""));
        String sub = player.optString("subtype", "");
        if (sub.equalsIgnoreCase("ballondor") || ctl.contains("\u91d1\u7403") || ctl.toLowerCase().contains("ballon")) {
            originalBanner = "ballondor";
        } else if (ctl.contains("\u53f2\u8bd7") || ctl.equalsIgnoreCase("epic") || sub.equalsIgnoreCase("epic")) {
            originalBanner = "epic";
        } else if (ctl.contains("Show") || ctl.contains("showtime") || sub.equalsIgnoreCase("showtime") || ctl.equalsIgnoreCase("featured")) {
            originalBanner = "showtime";
        } else if (ctl.contains("Big") || ctl.equalsIgnoreCase("bigtime") || sub.equalsIgnoreCase("bigtime")) {
            originalBanner = "bigtime";
        } else {
            originalBanner = "original";
        }
        selectedBanner = originalBanner;
    }

    public void attach(final Activity a, LinearLayout parent) {
        LinearLayout container = new LinearLayout(a);
        container.setOrientation(LinearLayout.VERTICAL);
        container.setPadding(dp(a, 12), dp(a, 12), dp(a, 12), dp(a, 12));
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(0xFF1E2638);
        gd.setCornerRadius(dp(a, 12));
        gd.setStroke(dp(a, 1), 0xFF3B4866);
        container.setBackground(gd);

        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        );
        lp.topMargin = dp(a, 10);
        lp.bottomMargin = dp(a, 10);
        container.setLayoutParams(lp);

        TextView title = new TextView(a);
        title.setText("Card Banner & Theme");
        title.setTextSize(15);
        title.setTextColor(0xFFFFFFFF);
        container.addView(title);

        TextView desc = new TextView(a);
        desc.setText("Choose the card banner style (Epic, Show Time, Big Time, Ballon d'Or). Changes apply immediately on save.");
        desc.setTextSize(12);
        desc.setTextColor(0xFF8E9BAE);
        desc.setPadding(0, dp(a, 4), 0, dp(a, 8));
        container.addView(desc);

        String origName = "Default Card";
        if (originalBanner.equals("ballondor")) origName = "Ballon d'Or";
        else if (originalBanner.equals("epic")) origName = "Epic";
        else if (originalBanner.equals("showtime")) origName = "Show Time";
        else if (originalBanner.equals("bigtime")) origName = "Big Time";

        String[] bannerOptions = new String[]{
            "Keep Original (" + origName + ")",
            "Ballon d'Or \u00b7 Collector Banner (WPOTY 2026)",
            "Epic \u00b7 Gold Legend Banner (0500 Series)",
            "Show Time \u00b7 Neon Glow Banner (0601 Series)",
            "Big Time \u00b7 Iconic Highlight Banner (0501 Series)"
        };

        Spinner spinner = PlayerEditorPanel.spinner(a, bannerOptions);
        int initSel = 0;
        if (originalBanner.equals("ballondor")) initSel = 1;
        else if (originalBanner.equals("epic")) initSel = 2;
        else if (originalBanner.equals("showtime")) initSel = 3;
        else if (originalBanner.equals("bigtime")) initSel = 4;
        spinner.setSelection(initSel);

        spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> p, View v, int pos, long id) {
                if (pos == 1) selectedBanner = "ballondor";
                else if (pos == 2) selectedBanner = "epic";
                else if (pos == 3) selectedBanner = "showtime";
                else if (pos == 4) selectedBanner = "bigtime";
                else selectedBanner = originalBanner;
            }

            @Override
            public void onNothingSelected(AdapterView<?> p) {}
        });
        container.addView(spinner);

        parent.addView(container);
    }

    public void applyChanges(JSONObject changes) {
        try {
            if (!selectedBanner.equals(originalBanner) && !selectedBanner.equals("original")) {
                changes.put("banner", selectedBanner);
            }
        } catch (Exception e) {
        }
    }

    private int dp(Activity a, int v) {
        return (int) (v * a.getResources().getDisplayMetrics().density);
    }
}
