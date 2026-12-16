package org.efootballrevival.resources;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.efootball.revival.resources.R;

public final class ResourceActivity extends Activity {

    private static final String MAIN_PKG_PRIMARY = "com.efootball.revival.mod73";
    private static final String MAIN_PKG_FALLBACK = "com.efootball.revival.local";

    private LinearLayout content;
    private TextView stateBadge;
    private TextView stateText;
    private TextView batteryText;

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }

    private boolean complete() {
        return getSharedPreferences("import-receipt", 0).getLong("completed", 0L) > 0L;
    }

    private String resolveInstalledGamePackage() {
        PackageManager pm = getPackageManager();
        if (pm.getLaunchIntentForPackage(MAIN_PKG_PRIMARY) != null) {
            return MAIN_PKG_PRIMARY;
        }
        if (pm.getLaunchIntentForPackage(MAIN_PKG_FALLBACK) != null) {
            return MAIN_PKG_FALLBACK;
        }
        return MAIN_PKG_PRIMARY;
    }

    private void openDetails() {
        try {
            Intent i = new Intent(
                    "android.settings.APPLICATION_DETAILS_SETTINGS",
                    Uri.parse("package:" + getPackageName())
            );
            startActivity(i);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, "Manage battery optimization for this app in System Settings.", Toast.LENGTH_LONG).show();
        }
    }

    private Button addActionButton(String label, int styleMode, Runnable action) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setAllCaps(false);
        btn.setTextSize(15f);
        btn.setTypeface(Typeface.DEFAULT_BOLD);
        btn.setStateListAnimator(null);

        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(14));
        if (styleMode == 0) {
            bg.setOrientation(GradientDrawable.Orientation.LEFT_RIGHT);
            bg.setColors(new int[]{0xFFE6BE5C, 0xFFC7932E});
            btn.setTextColor(0xFF071122);
        } else if (styleMode == 1) {
            bg.setColor(0xFF13274B);
            bg.setStroke(dp(1), 0xFF2B518F);
            btn.setTextColor(0xFFF1F5FC);
        } else {
            bg.setColor(0xFF0B172E);
            bg.setStroke(dp(1), 0xFF334B72);
            btn.setTextColor(0xFFB9C9E4);
        }
        btn.setBackground(bg);

        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(52)
        );
        lp.topMargin = dp(11);
        content.addView(btn, lp);
        btn.setOnClickListener(v -> action.run());
        return btn;
    }

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        Window win = getWindow();
        win.setStatusBarColor(0xFF060E1F);
        win.setNavigationBarColor(0xFF050B18);
        if (Build.VERSION.SDK_INT >= 23) {
            win.getDecorView().setSystemUiVisibility(0);
        }

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        GradientDrawable pageBg = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xFF08152E, 0xFF061024, 0xFF040915}
        );
        scroll.setBackground(pageBg);

        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.VERTICAL);
        outer.setGravity(Gravity.CENTER_HORIZONTAL);
        outer.setPadding(dp(20), dp(28), dp(20), dp(28));
        scroll.addView(outer);

        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        int maxW = Math.min(dp(480), getResources().getDisplayMetrics().widthPixels - dp(40));
        outer.addView(content, new LinearLayout.LayoutParams(maxW, LinearLayout.LayoutParams.WRAP_CONTENT));
        setContentView(scroll);

        // Top Crest + Brand Header
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setGravity(Gravity.CENTER_HORIZONTAL);
        content.addView(header);

        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.hayo_crest_data);
        crest.setScaleType(ImageView.ScaleType.FIT_CENTER);
        LinearLayout.LayoutParams crestLp = new LinearLayout.LayoutParams(dp(84), dp(84));
        crestLp.bottomMargin = dp(12);
        header.addView(crest, crestLp);

        TextView eyebrow = new TextView(this);
        eyebrow.setText("HAYO FOOTBALL  ·  HAYO 26");
        eyebrow.setTextColor(0xFF56C8FF);
        eyebrow.setTextSize(12f);
        eyebrow.setLetterSpacing(0.14f);
        eyebrow.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(eyebrow);

        TextView title = new TextView(this);
        title.setText("HAYO DATA PACK");
        title.setTextColor(0xFFF6F9FF);
        title.setTextSize(26f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        titleLp.topMargin = dp(4);
        header.addView(title, titleLp);

        TextView subtitle = new TextView(this);
        subtitle.setText("Official Offline Asset Pack (2.8 GB)");
        subtitle.setTextColor(0xFF9EB3D6);
        subtitle.setTextSize(13.5f);
        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        subLp.topMargin = dp(2);
        subLp.bottomMargin = dp(18);
        header.addView(subtitle, subLp);

        // Status Card
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(16), dp(16), dp(16), dp(16));
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(0xFF0D1E3D);
        cardBg.setCornerRadius(dp(16));
        cardBg.setStroke(dp(1), 0xFF1F3B6E);
        card.setBackground(cardBg);
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        cardLp.bottomMargin = dp(10);
        content.addView(card, cardLp);

        stateBadge = new TextView(this);
        stateBadge.setText("DATA PACK READY");
        stateBadge.setTextSize(11f);
        stateBadge.setTypeface(Typeface.DEFAULT_BOLD);
        stateBadge.setLetterSpacing(0.08f);
        stateBadge.setPadding(dp(10), dp(4), dp(10), dp(4));
        LinearLayout.LayoutParams badgeLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        badgeLp.bottomMargin = dp(10);
        card.addView(stateBadge, badgeLp);

        stateText = new TextView(this);
        stateText.setText("Data pack installed and ready to connect to HAYO FOOTBALL.");
        stateText.setTextColor(0xFFF3F7FF);
        stateText.setTextSize(15f);
        stateText.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(stateText);

        TextView guide = new TextView(this);
        guide.setText("Open the main HAYO FOOTBALL app and tap Enter Game to import assets automatically. Keep the game in the foreground with the screen on during import.");
        guide.setTextColor(0xFFA7BBD9);
        guide.setTextSize(13f);
        guide.setLineSpacing(dp(3), 1f);
        LinearLayout.LayoutParams guideLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        guideLp.topMargin = dp(6);
        card.addView(guide, guideLp);

        View divider = new View(this);
        divider.setBackgroundColor(0xFF1E3765);
        LinearLayout.LayoutParams divLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(1)
        );
        divLp.topMargin = dp(12);
        divLp.bottomMargin = dp(12);
        card.addView(divider, divLp);

        batteryText = new TextView(this);
        batteryText.setText("Checking battery policy status...");
        batteryText.setTextColor(0xFFC8D7F0);
        batteryText.setTextSize(13f);
        batteryText.setLineSpacing(dp(3), 1f);
        card.addView(batteryText);

        // Action Buttons
        addActionButton("Open HAYO FOOTBALL & Import Data", 0, () -> {
            String targetPkg = resolveInstalledGamePackage();
            Intent launch = getPackageManager().getLaunchIntentForPackage(targetPkg);
            if (launch == null) {
                new AlertDialog.Builder(this)
                        .setTitle("HAYO FOOTBALL Not Installed")
                        .setMessage("Please install the main HAYO FOOTBALL APK first, then tap this button again to import the offline data pack.")
                        .setPositiveButton("OK", null)
                        .show();
            } else {
                startActivity(launch);
            }
        });

        addActionButton("Battery Policy (Set Unrestricted)", 1, () -> BatteryPolicy.open(this));

        addActionButton("Uninstall Data Pack After Import", 2, () -> {
            if (!complete()) {
                new AlertDialog.Builder(this)
                        .setTitle("Import Not Recorded Yet")
                        .setMessage("HAYO FOOTBALL has not recorded a completed import from this data pack yet. Launch HAYO FOOTBALL first until resource verification finishes.")
                        .setPositiveButton("OK", null)
                        .show();
                return;
            }
            new AlertDialog.Builder(this)
                    .setTitle("Uninstall HAYO DATA?")
                    .setMessage("HAYO FOOTBALL has already finished importing these assets. Removing HAYO DATA will not delete your game files or save data inside HAYO FOOTBALL (do not uninstall the main HAYO FOOTBALL app).")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Uninstall", (d, which) -> {
                        try {
                            startActivity(new Intent("android.intent.action.DELETE", Uri.parse("package:" + getPackageName())));
                        } catch (ActivityNotFoundException e) {
                            openDetails();
                        }
                    })
                    .show();
        });

        TextView note = new TextView(this);
        note.setText("Once import finishes, you may safely uninstall HAYO DATA to free storage space. Future HAYO FOOTBALL APK updates will keep your imported data intact.");
        note.setTextColor(0xFF839AC0);
        note.setTextSize(12.5f);
        note.setLineSpacing(dp(3), 1f);
        LinearLayout.LayoutParams noteLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
        noteLp.topMargin = dp(16);
        noteLp.bottomMargin = dp(16);
        content.addView(note, noteLp);

        // Footer Brand Strip (@Hayoyoyoj)
        LinearLayout footer = new LinearLayout(this);
        footer.setOrientation(LinearLayout.VERTICAL);
        footer.setPadding(dp(14), dp(12), dp(14), dp(12));
        GradientDrawable footBg = new GradientDrawable();
        footBg.setColor(0xFF0A162D);
        footBg.setCornerRadius(dp(12));
        footBg.setStroke(dp(1), 0xFF1A315A);
        footer.setBackground(footBg);
        content.addView(footer);

        TextView tgRow = new TextView(this);
        tgRow.setText("Official Telegram  ·  t.me/Hayoyoyoj  ↗");
        tgRow.setTextColor(0xFF63D0FF);
        tgRow.setTextSize(13.5f);
        tgRow.setTypeface(Typeface.DEFAULT_BOLD);
        tgRow.setPadding(0, dp(4), 0, dp(4));
        tgRow.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://t.me/Hayoyoyoj")));
            } catch (ActivityNotFoundException e) {
                Toast.makeText(this, "Visit t.me/Hayoyoyoj in your browser.", Toast.LENGTH_LONG).show();
            }
        });
        footer.addView(tgRow);

        TextView handleRow = new TextView(this);
        handleRow.setText("Creator  ·  @Hayoyoyoj  (tap to copy)");
        handleRow.setTextColor(0xFFD6B463);
        handleRow.setTextSize(12.5f);
        handleRow.setPadding(0, dp(4), 0, dp(4));
        handleRow.setOnClickListener(v -> {
            ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("Telegram", "@Hayoyoyoj"));
                Toast.makeText(this, "Copied @Hayoyoyoj to clipboard.", Toast.LENGTH_SHORT).show();
            }
        });
        footer.addView(handleRow);
    }

    @Override
    protected void onResume() {
        super.onResume();
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        boolean resFree = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        String mainPkg = resolveInstalledGamePackage();
        boolean gameFree = pm != null && pm.isIgnoringBatteryOptimizations(mainPkg);

        String okStr = "Unrestricted (Optimal)";
        String limStr = "Battery Optimized";
        batteryText.setText(
                "Battery Policy\n"
                        + "• HAYO DATA: " + (resFree ? okStr : limStr) + "\n"
                        + "• HAYO FOOTBALL: " + (gameFree ? okStr : limStr) + "\n"
                        + "If optimized, set both apps to 'Unrestricted' so the 2.8 GB import never pauses in the background."
        );

        boolean done = complete();
        GradientDrawable badgeBg = new GradientDrawable();
        badgeBg.setCornerRadius(dp(99));
        if (done) {
            badgeBg.setColor(0xFF103A29);
            badgeBg.setStroke(dp(1), 0xFF22C55E);
            stateBadge.setTextColor(0xFF4ADE80);
            stateBadge.setText("IMPORT COMPLETE");
            stateText.setText("HAYO FOOTBALL recorded import complete · Safe to uninstall this data pack.");
        } else {
            badgeBg.setColor(0xFF33260D);
            badgeBg.setStroke(dp(1), 0xFFE6BE5C);
            stateBadge.setTextColor(0xFFF6D379);
            stateBadge.setText("DATA PACK READY");
            stateText.setText("Data pack installed · Waiting for import from HAYO FOOTBALL.");
        }
        stateBadge.setBackground(badgeBg);
    }
}
