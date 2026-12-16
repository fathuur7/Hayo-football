package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.json.JSONObject;

public class BodyEditor {
    public static BodyEditor current;

    // Canonical UCL / EA FC 25 Broadcast palette (matches BootScreenUi)
    private static final int SURFACE_PRIMARY = 0xFF0B1730;
    private static final int SURFACE_INSET = 0xFF071124;
    private static final int SURFACE_ELEVATED = 0xFF102242;
    private static final int SURFACE_PRESSED = 0xFF18315C;
    private static final int BORDER_HAIRLINE = 0xFF254170;
    private static final int BORDER_SUBTLE = 0xFF1A3056;
    private static final int BORDER_GOLD_SUBTLE = 0xFF1E568A;
    private static final int ACCENT_GOLD = 0xFF00D4FF;
    private static final int ACCENT_GOLD_LIGHT = 0xFF38BDF8;
    private static final int ACCENT_GOLD_INK = 0xFF040A18;
    private static final int ACCENT_GOLD_TINT = 0xFF09223B;
    private static final int INK_PRIMARY = 0xFFEEF5FF;
    private static final int INK_SECONDARY = 0xFF94B4DA;
    private static final int INK_SOFT = 0xFFCCE0F5;
    private static final int STATE_READY = 0xFF22C55E;
    private static final int STATE_READY_TEXT = 0xFF4ADE80;
    private static final int STATE_READY_BG = 0xFF0B2524;
    private static final int STATE_READY_BORDER = 0xFF174E45;
    private static final int RIPPLE_DARK = 0x24FFFFFF;

    // Exact eFHUB Physics progress bar bounds (e15d05f8810f898d.js & 0069de96be42cf33.js)
    public static final double MIN_LEG_COVERAGE = 149.6;
    public static final double MAX_LEG_COVERAGE = 203.1;
    public static final double MIN_ARM_COVERAGE = 138.2;
    public static final double MAX_ARM_COVERAGE = 188.4;
    public static final double MIN_JUMPING_HEIGHT = 227.3;
    public static final double MAX_JUMPING_HEIGHT = 290.4;
    public static final double MIN_TORSO_COLLISION = 43.2;
    public static final double MAX_TORSO_COLLISION = 57.6;
    public static final double MIN_LEG_HEIGHT = 154.0;
    public static final double MAX_LEG_HEIGHT = 213.0;

    // Base attributes
    public int height;
    public int weight;
    public int body;
    public int jumping;

    public int initialHeight;
    public int initialWeight;
    public int initialBody;

    // Foot dominance & Weak Foot (0-3)
    public int strongerFoot = 0;      // 0 = Right, 1 = Left
    public int weakFootUsage = 2;     // 0 = Almost Never, 1 = Rarely, 2 = Occasionally, 3 = Regularly
    public int weakFootAccuracy = 2;  // 0 = Low, 1 = Medium, 2 = High, 3 = Very High

    public int initialStrongerFoot = 0;
    public int initialWeakFootUsage = 2;
    public int initialWeakFootAccuracy = 2;

    // 11 Player Model Proportions (0 - 14, default 7, hydrated from PlayerAppearance.bin)
    public int armLength = 7;
    public int shoulderWidth = 7;
    public int neckLength = 7;
    public int chestMeasurement = 7;
    public int neckSize = 7;
    public int shoulderHeight = 7;
    public int legLength = 7;
    public int thighSize = 7;
    public int waistSize = 7;
    public int armSize = 7;
    public int calfSize = 7;

    // Initial saved PlayerAppearance.bin proportions (for lossless diffing & Reset to Stock)
    public int initialArmLength = 7;
    public int initialShoulderWidth = 7;
    public int initialNeckLength = 7;
    public int initialChestMeasurement = 7;
    public int initialNeckSize = 7;
    public int initialShoulderHeight = 7;
    public int initialLegLength = 7;
    public int initialThighSize = 7;
    public int initialWaistSize = 7;
    public int initialArmSize = 7;
    public int initialCalfSize = 7;

    // Physics metrics (exact 73/73-verified eFHUB formulas)
    public double legCoverageRadius;
    public double armCoverageRadius;
    public double jumpingHeight;
    public double torsoCollision;
    public int legLengthBasedHeight;

    // UI references
    private Activity boundActivity;
    private TextView heightLabel;
    private TextView weightLabel;
    private TextView bodyLabel;
    private TextView footStatusLabel;
    private TextView footStatusPill;
    private TextView wfuLabel;
    private TextView wfaLabel;
    private Button btnRightFoot;
    private Button btnLeftFoot;
    private Button btnBothRight;
    private Button btnBothLeft;
    private final Button[] wfuButtons = new Button[4];
    private final Button[] wfaButtons = new Button[4];
    private final Button[] postureButtons = new Button[8];
    private final Button[] heightPresetButtons = new Button[4];
    private final Button[] weightPresetButtons = new Button[4];
    private final int[] heightPresetValues = new int[]{170, 180, 190, 200};
    private final int[] weightPresetValues = new int[]{65, 75, 85, 95};

    private Button resetModelBtn;
    private final List<Runnable> sliderRefreshers = new ArrayList<Runnable>();

    private TextView physicsCaptionView;
    private TextView legCoverageView;
    private TextView armCoverageView;
    private TextView jumpingHeightView;
    private TextView torsoCollisionView;
    private TextView legHeightView;

    private SpectrumBarView legCoverageBar;
    private SpectrumBarView armCoverageBar;
    private SpectrumBarView jumpingHeightBar;
    private SpectrumBarView torsoCollisionBar;
    private SpectrumBarView legHeightBar;

    public BodyEditor(JSONObject player) {
        this.height = player.optInt("height", 180);
        if (this.height < 150 || this.height > 215) {
            this.height = 180;
        }
        this.weight = player.optInt("weight", 75);
        if (this.weight < 45 || this.weight > 130) {
            this.weight = 75;
        }
        this.body = player.optInt("body", 0);
        if (this.body < 0 || this.body > 7) {
            this.body = 0;
        }

        this.initialHeight = this.height;
        this.initialWeight = this.weight;
        this.initialBody = this.body;

        this.strongerFoot = player.optInt("stronger_foot", 0) == 1 ? 1 : 0;
        this.weakFootUsage = Math.max(0, Math.min(3, player.optInt("weak_foot_usage", 2)));
        this.weakFootAccuracy = Math.max(0, Math.min(3, player.optInt("weak_foot_accuracy", 2)));

        this.initialStrongerFoot = this.strongerFoot;
        this.initialWeakFootUsage = this.weakFootUsage;
        this.initialWeakFootAccuracy = this.weakFootAccuracy;

        // Verified: parameters[39] = Jumping (NOT 33, which is weak_foot_accuracy)
        JSONObject abilities = player.optJSONObject("abilities");
        if (abilities != null) {
            this.jumping = abilities.optInt("39", abilities.optInt("jumping", 70));
        } else {
            this.jumping = 70;
        }

        JSONObject bm = player.optJSONObject("body_model");
        if (bm != null) {
            this.armLength = clampModel(bm.optInt("arm_length", 7));
            this.shoulderWidth = clampModel(bm.optInt("shoulder_width", 7));
            this.neckLength = clampModel(bm.optInt("neck_length", 7));
            this.chestMeasurement = clampModel(bm.optInt("chest_measurement", 7));
            this.neckSize = clampModel(bm.optInt("neck_size", 7));
            this.shoulderHeight = clampModel(bm.optInt("shoulder_height", 7));
            this.legLength = clampModel(bm.optInt("leg_length", 7));
            this.thighSize = clampModel(bm.optInt("thigh_size", 7));
            this.waistSize = clampModel(bm.optInt("waist_size", 7));
            this.armSize = clampModel(bm.optInt("arm_size", 7));
            this.calfSize = clampModel(bm.optInt("calf_size", 7));
        }

        this.initialArmLength = this.armLength;
        this.initialShoulderWidth = this.shoulderWidth;
        this.initialNeckLength = this.neckLength;
        this.initialChestMeasurement = this.chestMeasurement;
        this.initialNeckSize = this.neckSize;
        this.initialShoulderHeight = this.shoulderHeight;
        this.initialLegLength = this.legLength;
        this.initialThighSize = this.thighSize;
        this.initialWaistSize = this.waistSize;
        this.initialArmSize = this.armSize;
        this.initialCalfSize = this.calfSize;

        computePhysics();
        current = this;
    }

    private static int clampModel(int v) {
        return Math.max(0, Math.min(14, v));
    }

    private static double round1(double value) {
        return Math.round(value * 10.0) / 10.0;
    }

    private static String loc(String en, String zh) {
        return UiStrings.isEnglish() ? en : zh;
    }

    /**
     * Exact eFHUB progress bar fill percentage [2..100].
     */
    public static int calcPhysicsBarPercent(double value, double min, double max) {
        if (max <= min) {
            return 50;
        }
        int pct = (int) Math.round(((value - min) / (max - min)) * 100.0);
        return Math.max(2, Math.min(100, pct));
    }

    /**
     * Live Jumping stat sync invoked from {@link PlayerEditorPanel.DevelopmentDraft#refresh()}.
     */
    public void setJumping(int jump) {
        int clamped = Math.max(1, Math.min(127, jump));
        if (this.jumping == clamped) {
            return;
        }
        this.jumping = clamped;
        updatePhysicsUI();
    }

    /**
     * Exact 73/73-verified eFHUB physics & reach formulas (EFHUB_PLAYER_MODEL_SPEC.md).
     */
    public void computePhysics() {
        this.legLengthBasedHeight = this.height + (this.legLength - 7);
        this.legCoverageRadius = round1(
            this.height * (0.965 + 0.003 * (this.legLength - 7))
        );
        this.armCoverageRadius = round1(
            this.height * (0.908 + (0.08 / 14.0) * (this.armLength - 7) + 0.000996 * (this.shoulderWidth - 7))
        );
        this.jumpingHeight = round1(
            this.height * (1.0 + 0.02 * ((this.neckLength - 7) / 14.0)) + (this.jumping - 40) * 0.66 + 56.0
        );
        this.torsoCollision = round1(
            this.height * (0.27886 + 0.0016 * (this.shoulderWidth - 7)
                + 0.000222 * ((this.chestMeasurement - 7) + (this.waistSize - 7) + (this.thighSize - 7)))
        );
    }

    public boolean isBodyModelChanged() {
        return this.armLength != this.initialArmLength
            || this.shoulderWidth != this.initialShoulderWidth
            || this.neckLength != this.initialNeckLength
            || this.chestMeasurement != this.initialChestMeasurement
            || this.neckSize != this.initialNeckSize
            || this.shoulderHeight != this.initialShoulderHeight
            || this.legLength != this.initialLegLength
            || this.thighSize != this.initialThighSize
            || this.waistSize != this.initialWaistSize
            || this.armSize != this.initialArmSize
            || this.calfSize != this.initialCalfSize;
    }

    private void resetModelToStock() {
        this.armLength = this.initialArmLength;
        this.shoulderWidth = this.initialShoulderWidth;
        this.neckLength = this.initialNeckLength;
        this.chestMeasurement = this.initialChestMeasurement;
        this.neckSize = this.initialNeckSize;
        this.shoulderHeight = this.initialShoulderHeight;
        this.legLength = this.initialLegLength;
        this.thighSize = this.initialThighSize;
        this.waistSize = this.initialWaistSize;
        this.armSize = this.initialArmSize;
        this.calfSize = this.initialCalfSize;
        for (int i = 0; i < sliderRefreshers.size(); i++) {
            sliderRefreshers.get(i).run();
        }
        updatePhysicsUI();
    }

    private String formatFootSummary() {
        boolean en = UiStrings.isEnglish();
        String dom = (this.strongerFoot == 1)
            ? (en ? "Left Foot" : "\u5de6\u811a")
            : (en ? "Right Foot" : "\u53f3\u811a");
        if (this.weakFootUsage == 3 && this.weakFootAccuracy == 3) {
            return en
                ? ("Both Feet Max (Regularly / Very High) \u00b7 Primary: " + dom)
                : ("\u53cc\u8db3\u6ee1\u7ea7 (\u7ecf\u5e38 / \u6781\u9ad8) \u00b7 \u4e3b\u529b\uff1a" + dom);
        }
        return dom
            + " \u00b7 " + EditorForm.weakFootUsageLabel(this.weakFootUsage, en)
            + " / " + EditorForm.weakFootAccuracyLabel(this.weakFootAccuracy, en);
    }

    private void updatePhysicsUI() {
        computePhysics();
        boolean en = UiStrings.isEnglish();
        if (heightLabel != null) {
            heightLabel.setText(en ? ("Height: " + this.height + " cm") : ("\u8eab\u9ad8\uff1a" + this.height + " cm"));
        }
        if (weightLabel != null) {
            weightLabel.setText(en ? ("Weight: " + this.weight + " kg") : ("\u4f53\u91cd\uff1a" + this.weight + " kg"));
        }
        if (bodyLabel != null) {
            bodyLabel.setText(en ? ("Body Posture (0-7): " + this.body) : ("\u4f53\u578b\u59ff\u6001 (0-7)\uff1a" + this.body));
        }
        if (footStatusLabel != null) {
            footStatusLabel.setText(formatFootSummary());
        }
        boolean bothMax = this.weakFootUsage == 3 && this.weakFootAccuracy == 3;
        if (footStatusPill != null && boundActivity != null) {
            footStatusPill.setText(bothMax
                ? (en ? "BOTH 3/3" : "\u53cc\u8db3\u6ee1\u7ea7")
                : (this.strongerFoot == 1 ? (en ? "LEFT" : "\u5de6\u811a") : (en ? "RIGHT" : "\u53f3\u811a")));
            footStatusPill.setTextColor(bothMax ? STATE_READY_TEXT : ACCENT_GOLD_LIGHT);
            footStatusPill.setBackground(roundedRect(
                bothMax ? STATE_READY_BG : ACCENT_GOLD_TINT,
                bothMax ? STATE_READY_BORDER : BORDER_GOLD_SUBTLE,
                dp(boundActivity, 6),
                dp(boundActivity, 1)
            ));
        }
        if (wfuLabel != null) {
            wfuLabel.setText(en
                ? ("Weak Foot Usage: " + this.weakFootUsage + " (" + EditorForm.weakFootUsageLabel(this.weakFootUsage, true) + ")")
                : ("\u9006\u8db3\u4f7f\u7528\u9891\u7387\uff1a" + this.weakFootUsage + " (" + EditorForm.weakFootUsageLabel(this.weakFootUsage, false) + ")"));
        }
        if (wfaLabel != null) {
            wfaLabel.setText(en
                ? ("Weak Foot Accuracy: " + this.weakFootAccuracy + " (" + EditorForm.weakFootAccuracyLabel(this.weakFootAccuracy, true) + ")")
                : ("\u9006\u8db3\u7cbe\u51c6\u5ea6\uff1a" + this.weakFootAccuracy + " (" + EditorForm.weakFootAccuracyLabel(this.weakFootAccuracy, false) + ")"));
        }

        if (boundActivity != null) {
            styleChoiceChip(boundActivity, btnRightFoot, this.strongerFoot == 0, false);
            styleChoiceChip(boundActivity, btnLeftFoot, this.strongerFoot == 1, false);
            styleChoiceChip(boundActivity, btnBothRight, bothMax && this.strongerFoot == 0, true);
            styleChoiceChip(boundActivity, btnBothLeft, bothMax && this.strongerFoot == 1, true);

            for (int i = 0; i < 4; i++) {
                styleChoiceChip(boundActivity, wfuButtons[i], this.weakFootUsage == i, false);
                styleChoiceChip(boundActivity, wfaButtons[i], this.weakFootAccuracy == i, false);
                styleChoiceChip(boundActivity, heightPresetButtons[i], this.height == heightPresetValues[i], false);
                styleChoiceChip(boundActivity, weightPresetButtons[i], this.weight == weightPresetValues[i], false);
            }
            for (int i = 0; i < 8; i++) {
                styleChoiceChip(boundActivity, postureButtons[i], this.body == i, false);
            }
            if (resetModelBtn != null) {
                boolean dirty = isBodyModelChanged();
                resetModelBtn.setEnabled(dirty);
                resetModelBtn.setAlpha(dirty ? 1.0f : 0.42f);
            }
        }

        if (physicsCaptionView != null) {
            physicsCaptionView.setText(en
                ? ("eFHUB Live \u00b7 Height " + this.height + " cm \u00b7 Jump " + this.jumping)
                : ("eFHUB \u5b9e\u65f6 \u00b7 \u8eab\u9ad8 " + this.height + " cm \u00b7 \u5f39\u8df3 " + this.jumping));
        }
        if (legCoverageView != null) {
            legCoverageView.setText(String.format(Locale.US, "%.1f cm", this.legCoverageRadius));
        }
        if (legCoverageBar != null) {
            legCoverageBar.setPercent(calcPhysicsBarPercent(this.legCoverageRadius, MIN_LEG_COVERAGE, MAX_LEG_COVERAGE));
        }
        if (armCoverageView != null) {
            armCoverageView.setText(String.format(Locale.US, "%.1f cm", this.armCoverageRadius));
        }
        if (armCoverageBar != null) {
            armCoverageBar.setPercent(calcPhysicsBarPercent(this.armCoverageRadius, MIN_ARM_COVERAGE, MAX_ARM_COVERAGE));
        }
        if (jumpingHeightView != null) {
            jumpingHeightView.setText(String.format(Locale.US, "%.1f cm", this.jumpingHeight));
        }
        if (jumpingHeightBar != null) {
            jumpingHeightBar.setPercent(calcPhysicsBarPercent(this.jumpingHeight, MIN_JUMPING_HEIGHT, MAX_JUMPING_HEIGHT));
        }
        if (torsoCollisionView != null) {
            torsoCollisionView.setText(String.format(Locale.US, "%.1f cm", this.torsoCollision));
        }
        if (torsoCollisionBar != null) {
            torsoCollisionBar.setPercent(calcPhysicsBarPercent(this.torsoCollision, MIN_TORSO_COLLISION, MAX_TORSO_COLLISION));
        }
        if (legHeightView != null) {
            legHeightView.setText(this.legLengthBasedHeight + " cm");
        }
        if (legHeightBar != null) {
            legHeightBar.setPercent(calcPhysicsBarPercent(this.legLengthBasedHeight, MIN_LEG_HEIGHT, MAX_LEG_HEIGHT));
        }
    }

    private static int dp(Activity activity, int value) {
        return Math.max(1, Math.round(value * activity.getResources().getDisplayMetrics().density));
    }

    private static Typeface makeTypeface(int weight) {
        if (Build.VERSION.SDK_INT >= 28) {
            return Typeface.create(Typeface.SANS_SERIF, weight, false);
        }
        return weight >= 600 ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT;
    }

    private static GradientDrawable roundedRect(int fill, int stroke, int radiusPx, int strokePx) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fill);
        gd.setCornerRadius(radiusPx);
        if (stroke != 0 && strokePx > 0) {
            gd.setStroke(strokePx, stroke);
        }
        return gd;
    }

    private static Drawable makeRippleChip(Activity activity, int normalFill, int pressedFill, int borderColor, int radiusDp) {
        int r = dp(activity, radiusDp);
        int st = dp(activity, 1);
        StateListDrawable sld = new StateListDrawable();
        sld.addState(new int[]{android.R.attr.state_pressed}, roundedRect(pressedFill, borderColor, r, st));
        sld.addState(new int[0], roundedRect(normalFill, borderColor, r, st));
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_DARK), sld, roundedRect(0xFFFFFFFF, 0, r, 0));
    }

    private static Button makeChipButton(Activity activity, String text) {
        Button b = new Button(activity);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextSize(11.2f);
        b.setTypeface(makeTypeface(600));
        b.setFontFeatureSettings("tnum");
        b.setTextColor(INK_SOFT);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setSingleLine(true);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(activity, 5), dp(activity, 4), dp(activity, 5), dp(activity, 4));
        b.setBackground(makeRippleChip(activity, SURFACE_ELEVATED, SURFACE_PRESSED, BORDER_HAIRLINE, 8));
        return b;
    }

    private static void styleChoiceChip(Activity activity, Button b, boolean active, boolean emeraldAccent) {
        if (b == null) {
            return;
        }
        if (active) {
            int fill = emeraldAccent ? STATE_READY_BG : ACCENT_GOLD_TINT;
            int border = emeraldAccent ? STATE_READY_BORDER : ACCENT_GOLD;
            int ink = emeraldAccent ? STATE_READY_TEXT : ACCENT_GOLD_LIGHT;
            b.setBackground(makeRippleChip(activity, fill, SURFACE_PRESSED, border, 8));
            b.setTextColor(ink);
            b.setTypeface(makeTypeface(700));
        } else {
            int border = emeraldAccent ? STATE_READY_BORDER : BORDER_HAIRLINE;
            b.setBackground(makeRippleChip(activity, SURFACE_ELEVATED, SURFACE_PRESSED, border, 8));
            b.setTextColor(emeraldAccent ? STATE_READY_TEXT : INK_SOFT);
            b.setTypeface(makeTypeface(500));
        }
    }

    private static LinearLayout makeCard(Activity activity, boolean goldAccentBorder) {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(activity, 14), dp(activity, 12), dp(activity, 14), dp(activity, 12));
        card.setBackground(roundedRect(
            SURFACE_PRIMARY,
            goldAccentBorder ? BORDER_GOLD_SUBTLE : BORDER_HAIRLINE,
            dp(activity, 12),
            dp(activity, 1)
        ));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = dp(activity, 10);
        card.setLayoutParams(lp);
        return card;
    }

    private static View makeSectionTitleRow(Activity activity, String eyebrowText, View trailingView) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);

        View dash = new View(activity);
        dash.setBackground(roundedRect(ACCENT_GOLD, 0, dp(activity, 1), 0));
        LinearLayout.LayoutParams dashLp = new LinearLayout.LayoutParams(dp(activity, 10), dp(activity, 2));
        dashLp.rightMargin = dp(activity, 7);
        row.addView(dash, dashLp);

        TextView title = new TextView(activity);
        title.setText(eyebrowText);
        title.setTextSize(11.0f);
        title.setTextColor(ACCENT_GOLD_LIGHT);
        title.setTypeface(makeTypeface(700));
        title.setLetterSpacing(0.08f);
        row.addView(title, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        if (trailingView != null) {
            row.addView(trailingView);
        }
        return row;
    }

    private static LinearLayout.LayoutParams chipLp(Activity activity, int heightDp, int leftDp, int rightDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(activity, heightDp), 1.0f);
        lp.leftMargin = leftDp > 0 ? dp(activity, leftDp) : 0;
        lp.rightMargin = rightDp > 0 ? dp(activity, rightDp) : 0;
        return lp;
    }

    private interface ValueSetter {
        void set(int val);
        int get();
        int initial();
    }

    private void addSliderRow(final Activity activity, LinearLayout parent, String label, int rowIndex, final ValueSetter setter) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(activity, 8), dp(activity, 6), dp(activity, 8), dp(activity, 6));
        row.setBackground(roundedRect(
            rowIndex % 2 == 0 ? SURFACE_INSET : SURFACE_PRIMARY,
            BORDER_SUBTLE,
            dp(activity, 8),
            dp(activity, 1)
        ));
        LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        rowLp.topMargin = dp(activity, 4);
        row.setLayoutParams(rowLp);

        // Left column: Label + compact 0..14 eFHUB tier bar
        LinearLayout labelCol = new LinearLayout(activity);
        labelCol.setOrientation(LinearLayout.VERTICAL);

        final TextView lbl = new TextView(activity);
        lbl.setText(label);
        lbl.setTextSize(12.0f);
        lbl.setTextColor(INK_PRIMARY);
        lbl.setTypeface(makeTypeface(500));
        labelCol.addView(lbl);

        final TierMeterView meter = new TierMeterView(activity);
        LinearLayout.LayoutParams meterLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 4)
        );
        meterLp.topMargin = dp(activity, 4);
        meterLp.rightMargin = dp(activity, 10);
        labelCol.addView(meter, meterLp);

        row.addView(labelCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        // eFHUB tier-colored 0..14 numeric badge
        final TextView valBadge = new TextView(activity);
        valBadge.setTextSize(12.5f);
        valBadge.setTypeface(makeTypeface(700));
        valBadge.setFontFeatureSettings("tnum");
        valBadge.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams badgeLp = new LinearLayout.LayoutParams(dp(activity, 34), dp(activity, 28));
        badgeLp.rightMargin = dp(activity, 7);
        row.addView(valBadge, badgeLp);

        final Runnable refreshRow = new Runnable() {
            @Override
            public void run() {
                int v = setter.get();
                int fill = EditorForm.modelTierColor(v);
                int ink = EditorForm.modelTierTextColor(v);
                boolean modified = v != setter.initial();
                valBadge.setText(String.valueOf(v));
                valBadge.setTextColor(ink);
                valBadge.setBackground(roundedRect(
                    fill,
                    modified ? 0xFFFFFFFF : 0,
                    dp(activity, 6),
                    modified ? dp(activity, 1) : 0
                ));
                meter.setValue(v, fill);
            }
        };
        refreshRow.run();
        sliderRefreshers.add(refreshRow);

        Button minusBtn = makeChipButton(activity, "\u2212");
        minusBtn.setTextSize(14.0f);
        minusBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                int cur = Math.max(0, setter.get() - 1);
                setter.set(cur);
                refreshRow.run();
                updatePhysicsUI();
            }
        });
        LinearLayout.LayoutParams minusLp = new LinearLayout.LayoutParams(dp(activity, 34), dp(activity, 32));
        minusLp.rightMargin = dp(activity, 5);
        row.addView(minusBtn, minusLp);

        Button plusBtn = makeChipButton(activity, "+");
        plusBtn.setTextSize(14.0f);
        plusBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                int cur = Math.min(14, setter.get() + 1);
                setter.set(cur);
                refreshRow.run();
                updatePhysicsUI();
            }
        });
        row.addView(plusBtn, new LinearLayout.LayoutParams(dp(activity, 34), dp(activity, 32)));

        parent.addView(row);
    }

    private LinearLayout makeMetricTile(Activity activity, String label, TextView valView, SpectrumBarView barView) {
        LinearLayout tile = new LinearLayout(activity);
        tile.setOrientation(LinearLayout.VERTICAL);
        tile.setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 10), dp(activity, 8));
        tile.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(activity, 8), dp(activity, 1)));

        TextView lbl = new TextView(activity);
        lbl.setText(label);
        lbl.setTextSize(9.8f);
        lbl.setTextColor(INK_SECONDARY);
        lbl.setTypeface(makeTypeface(600));
        lbl.setLetterSpacing(0.05f);
        lbl.setSingleLine(true);
        tile.addView(lbl);

        valView.setTextSize(14.2f);
        valView.setTextColor(ACCENT_GOLD_LIGHT);
        valView.setTypeface(makeTypeface(700));
        valView.setFontFeatureSettings("tnum");
        valView.setPadding(0, dp(activity, 2), 0, dp(activity, 5));
        tile.addView(valView);

        tile.addView(barView, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 5)
        ));

        return tile;
    }

    public void attach(final Activity activity, LinearLayout parent) {
        this.boundActivity = activity;
        this.sliderRefreshers.clear();
        boolean en = UiStrings.isEnglish();

        LinearLayout container = new LinearLayout(activity);
        container.setOrientation(LinearLayout.VERTICAL);
        container.setPadding(0, dp(activity, 4), 0, dp(activity, 4));

        // =====================================================================
        // 1. FOOT DOMINANCE & WEAK FOOT CARD
        // =====================================================================
        LinearLayout footCard = makeCard(activity, true);

        footStatusPill = new TextView(activity);
        footStatusPill.setTextSize(10.0f);
        footStatusPill.setTypeface(makeTypeface(700));
        footStatusPill.setLetterSpacing(0.06f);
        footStatusPill.setPadding(dp(activity, 8), dp(activity, 3), dp(activity, 8), dp(activity, 3));

        footCard.addView(makeSectionTitleRow(
            activity,
            en ? "FOOT DOMINANCE & WEAK FOOT" : "\u60ef\u7528\u811a\u4e0e\u9006\u8db3\u8bbe\u7f6e",
            footStatusPill
        ));

        footStatusLabel = new TextView(activity);
        footStatusLabel.setText(formatFootSummary());
        footStatusLabel.setTextSize(12.0f);
        footStatusLabel.setTextColor(INK_SOFT);
        footStatusLabel.setFontFeatureSettings("tnum");
        footStatusLabel.setPadding(0, dp(activity, 6), 0, dp(activity, 8));
        footCard.addView(footStatusLabel);

        // Dominant Foot Row
        LinearLayout domRow1 = new LinearLayout(activity);
        domRow1.setOrientation(LinearLayout.HORIZONTAL);
        btnRightFoot = makeChipButton(activity, en ? "Right Foot" : "\u53f3\u811a (Right)");
        btnRightFoot.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                BodyEditor.this.strongerFoot = 0;
                updatePhysicsUI();
            }
        });
        domRow1.addView(btnRightFoot, chipLp(activity, 38, 0, 3));

        btnLeftFoot = makeChipButton(activity, en ? "Left Foot" : "\u5de6\u811a (Left)");
        btnLeftFoot.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                BodyEditor.this.strongerFoot = 1;
                updatePhysicsUI();
            }
        });
        domRow1.addView(btnLeftFoot, chipLp(activity, 38, 3, 0));
        footCard.addView(domRow1);

        // Both Feet Max 3/3 Row
        LinearLayout domRow2 = new LinearLayout(activity);
        domRow2.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams domRow2Lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        domRow2Lp.topMargin = dp(activity, 6);
        domRow2.setLayoutParams(domRow2Lp);

        btnBothRight = makeChipButton(activity, en ? "Both Feet Max (R+L 3/3)" : "\u53cc\u8db3\u6ee1\u7ea7 (\u53f3+\u5de6 3/3)");
        btnBothRight.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                BodyEditor.this.strongerFoot = 0;
                BodyEditor.this.weakFootUsage = 3;
                BodyEditor.this.weakFootAccuracy = 3;
                updatePhysicsUI();
            }
        });
        domRow2.addView(btnBothRight, chipLp(activity, 38, 0, 3));

        btnBothLeft = makeChipButton(activity, en ? "Both Feet Max (L+R 3/3)" : "\u53cc\u8db3\u6ee1\u7ea7 (\u5de6+\u53f3 3/3)");
        btnBothLeft.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                BodyEditor.this.strongerFoot = 1;
                BodyEditor.this.weakFootUsage = 3;
                BodyEditor.this.weakFootAccuracy = 3;
                updatePhysicsUI();
            }
        });
        domRow2.addView(btnBothLeft, chipLp(activity, 38, 3, 0));
        footCard.addView(domRow2);

        // Weak Foot Usage (0-3 exact eFHUB labels)
        wfuLabel = new TextView(activity);
        wfuLabel.setTextSize(12.0f);
        wfuLabel.setTextColor(INK_SECONDARY);
        wfuLabel.setTypeface(makeTypeface(500));
        wfuLabel.setPadding(0, dp(activity, 10), 0, dp(activity, 4));
        footCard.addView(wfuLabel);

        LinearLayout wfuRow = new LinearLayout(activity);
        wfuRow.setOrientation(LinearLayout.HORIZONTAL);
        String[] wfuNames = en
            ? new String[]{"0 Never", "1 Rarely", "2 Occas.", "3 Reg."}
            : new String[]{"0 \u6781\u5c11", "1 \u8f83\u5c11", "2 \u5076\u5c14", "3 \u7ecf\u5e38"};
        for (int i = 0; i < 4; i++) {
            final int val = i;
            Button b = makeChipButton(activity, wfuNames[i]);
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.weakFootUsage = val;
                    updatePhysicsUI();
                }
            });
            wfuButtons[i] = b;
            wfuRow.addView(b, chipLp(activity, 36, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        footCard.addView(wfuRow);

        // Weak Foot Accuracy (0-3 exact eFHUB labels)
        wfaLabel = new TextView(activity);
        wfaLabel.setTextSize(12.0f);
        wfaLabel.setTextColor(INK_SECONDARY);
        wfaLabel.setTypeface(makeTypeface(500));
        wfaLabel.setPadding(0, dp(activity, 10), 0, dp(activity, 4));
        footCard.addView(wfaLabel);

        LinearLayout wfaRow = new LinearLayout(activity);
        wfaRow.setOrientation(LinearLayout.HORIZONTAL);
        String[] wfaNames = en
            ? new String[]{"0 Low", "1 Med", "2 High", "3 V.High"}
            : new String[]{"0 \u8f83\u4f4e", "1 \u4e2d\u7b49", "2 \u8f83\u9ad8", "3 \u6781\u9ad8"};
        for (int i = 0; i < 4; i++) {
            final int val = i;
            Button b = makeChipButton(activity, wfaNames[i]);
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.weakFootAccuracy = val;
                    updatePhysicsUI();
                }
            });
            wfaButtons[i] = b;
            wfaRow.addView(b, chipLp(activity, 36, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        footCard.addView(wfaRow);

        container.addView(footCard);

        // =====================================================================
        // 2. HEIGHT, WEIGHT & POSTURE CARD
        // =====================================================================
        LinearLayout basicCard = makeCard(activity, false);
        basicCard.addView(makeSectionTitleRow(
            activity,
            en ? "HEIGHT, WEIGHT & POSTURE" : "\u8eab\u9ad8\u3001\u4f53\u91cd\u4e0e\u59ff\u6001",
            null
        ));

        // Height
        heightLabel = new TextView(activity);
        heightLabel.setTextSize(13.0f);
        heightLabel.setTextColor(INK_PRIMARY);
        heightLabel.setTypeface(makeTypeface(600));
        heightLabel.setFontFeatureSettings("tnum");
        heightLabel.setPadding(0, dp(activity, 10), 0, dp(activity, 5));
        basicCard.addView(heightLabel);

        LinearLayout hDeltaRow = new LinearLayout(activity);
        hDeltaRow.setOrientation(LinearLayout.HORIZONTAL);
        int[] hDeltas = new int[]{-5, -1, 1, 5};
        String[] hDeltaLabels = new String[]{"-5", "-1", "+1", "+5"};
        for (int i = 0; i < hDeltas.length; i++) {
            final int delta = hDeltas[i];
            Button b = makeChipButton(activity, hDeltaLabels[i]);
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.height = Math.max(150, Math.min(215, BodyEditor.this.height + delta));
                    updatePhysicsUI();
                }
            });
            hDeltaRow.addView(b, chipLp(activity, 36, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        basicCard.addView(hDeltaRow);

        LinearLayout hPresetRow = new LinearLayout(activity);
        hPresetRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams hpLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        hpLp.topMargin = dp(activity, 5);
        hPresetRow.setLayoutParams(hpLp);
        for (int i = 0; i < heightPresetValues.length; i++) {
            final int preset = heightPresetValues[i];
            Button b = makeChipButton(activity, preset + " cm");
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.height = preset;
                    updatePhysicsUI();
                }
            });
            heightPresetButtons[i] = b;
            hPresetRow.addView(b, chipLp(activity, 34, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        basicCard.addView(hPresetRow);

        // Weight
        weightLabel = new TextView(activity);
        weightLabel.setTextSize(13.0f);
        weightLabel.setTextColor(INK_PRIMARY);
        weightLabel.setTypeface(makeTypeface(600));
        weightLabel.setFontFeatureSettings("tnum");
        weightLabel.setPadding(0, dp(activity, 12), 0, dp(activity, 5));
        basicCard.addView(weightLabel);

        LinearLayout wDeltaRow = new LinearLayout(activity);
        wDeltaRow.setOrientation(LinearLayout.HORIZONTAL);
        int[] wDeltas = new int[]{-5, -1, 1, 5};
        String[] wDeltaLabels = new String[]{"-5", "-1", "+1", "+5"};
        for (int i = 0; i < wDeltas.length; i++) {
            final int delta = wDeltas[i];
            Button b = makeChipButton(activity, wDeltaLabels[i]);
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.weight = Math.max(45, Math.min(130, BodyEditor.this.weight + delta));
                    updatePhysicsUI();
                }
            });
            wDeltaRow.addView(b, chipLp(activity, 36, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        basicCard.addView(wDeltaRow);

        LinearLayout wPresetRow = new LinearLayout(activity);
        wPresetRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams wpLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        wpLp.topMargin = dp(activity, 5);
        wPresetRow.setLayoutParams(wpLp);
        for (int i = 0; i < weightPresetValues.length; i++) {
            final int preset = weightPresetValues[i];
            Button b = makeChipButton(activity, preset + " kg");
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.weight = preset;
                    updatePhysicsUI();
                }
            });
            weightPresetButtons[i] = b;
            wPresetRow.addView(b, chipLp(activity, 34, i == 0 ? 0 : 2, i == 3 ? 0 : 2));
        }
        basicCard.addView(wPresetRow);

        // Posture (0-7)
        bodyLabel = new TextView(activity);
        bodyLabel.setTextSize(13.0f);
        bodyLabel.setTextColor(INK_PRIMARY);
        bodyLabel.setTypeface(makeTypeface(600));
        bodyLabel.setFontFeatureSettings("tnum");
        bodyLabel.setPadding(0, dp(activity, 12), 0, dp(activity, 5));
        basicCard.addView(bodyLabel);

        LinearLayout bRow = new LinearLayout(activity);
        bRow.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < 8; i++) {
            final int bType = i;
            Button b = makeChipButton(activity, String.valueOf(bType));
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    BodyEditor.this.body = bType;
                    updatePhysicsUI();
                }
            });
            postureButtons[i] = b;
            bRow.addView(b, chipLp(activity, 36, i == 0 ? 0 : 2, i == 7 ? 0 : 2));
        }
        basicCard.addView(bRow);

        container.addView(basicCard);

        // =====================================================================
        // 3. PLAYER MODEL PROPORTIONS (11 SLIDERS - EXACT EFHUB ORDER & TIERS)
        // =====================================================================
        LinearLayout modelCard = makeCard(activity, false);

        resetModelBtn = makeChipButton(activity, en ? "Reset to Stock" : "\u6062\u590d\u539f\u503c");
        resetModelBtn.setTextSize(10.5f);
        resetModelBtn.setPadding(dp(activity, 9), dp(activity, 4), dp(activity, 9), dp(activity, 4));
        resetModelBtn.setLayoutParams(new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 28)
        ));
        resetModelBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                resetModelToStock();
            }
        });

        modelCard.addView(makeSectionTitleRow(
            activity,
            en ? "PLAYER MODEL PROPORTIONS (0-14)" : "\u7403\u5458\u4f53\u578b\u6bd4\u4f8b (0-14)",
            resetModelBtn
        ));

        TextView modelNote = new TextView(activity);
        modelNote.setText(en
            ? "Synced with PlayerAppearance.bin (dt870). Tier colors match eFHUB (0-4 / 5-8 / 9-11 / 12-14)."
            : "\u540c\u6b65 PlayerAppearance.bin (dt870)\u3002\u5206\u6863\u914d\u8272\u4e0e eFHUB \u5b8c\u5168\u4e00\u81f4 (0-4 / 5-8 / 9-11 / 12-14)\u3002");
        modelNote.setTextSize(11.2f);
        modelNote.setTextColor(INK_SECONDARY);
        modelNote.setPadding(0, dp(activity, 5), 0, dp(activity, 6));
        modelCard.addView(modelNote);

        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("arm_length", en), 0, new ValueSetter() {
            public void set(int val) { armLength = val; }
            public int get() { return armLength; }
            public int initial() { return initialArmLength; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("shoulder_width", en), 1, new ValueSetter() {
            public void set(int val) { shoulderWidth = val; }
            public int get() { return shoulderWidth; }
            public int initial() { return initialShoulderWidth; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("neck_length", en), 2, new ValueSetter() {
            public void set(int val) { neckLength = val; }
            public int get() { return neckLength; }
            public int initial() { return initialNeckLength; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("chest_measurement", en), 3, new ValueSetter() {
            public void set(int val) { chestMeasurement = val; }
            public int get() { return chestMeasurement; }
            public int initial() { return initialChestMeasurement; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("neck_size", en), 4, new ValueSetter() {
            public void set(int val) { neckSize = val; }
            public int get() { return neckSize; }
            public int initial() { return initialNeckSize; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("shoulder_height", en), 5, new ValueSetter() {
            public void set(int val) { shoulderHeight = val; }
            public int get() { return shoulderHeight; }
            public int initial() { return initialShoulderHeight; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("leg_length", en), 6, new ValueSetter() {
            public void set(int val) { legLength = val; }
            public int get() { return legLength; }
            public int initial() { return initialLegLength; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("thigh_size", en), 7, new ValueSetter() {
            public void set(int val) { thighSize = val; }
            public int get() { return thighSize; }
            public int initial() { return initialThighSize; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("waist_size", en), 8, new ValueSetter() {
            public void set(int val) { waistSize = val; }
            public int get() { return waistSize; }
            public int initial() { return initialWaistSize; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("arm_size", en), 9, new ValueSetter() {
            public void set(int val) { armSize = val; }
            public int get() { return armSize; }
            public int initial() { return initialArmSize; }
        });
        addSliderRow(activity, modelCard, EditorForm.bodyModelFieldLabel("calf_size", en), 10, new ValueSetter() {
            public void set(int val) { calfSize = val; }
            public int get() { return calfSize; }
            public int initial() { return initialCalfSize; }
        });

        container.addView(modelCard);

        // =====================================================================
        // 4. PHYSICS & REACH TELEMETRY CARD (EXACT EFHUB ORDER & BOUNDS)
        // =====================================================================
        LinearLayout physicsCard = makeCard(activity, true);
        physicsCard.addView(makeSectionTitleRow(
            activity,
            en ? "PHYSICS & REACH TELEMETRY" : "\u7269\u7406\u6a21\u578b\u4e0e\u8986\u76d6\u8303\u56f4",
            null
        ));

        physicsCaptionView = new TextView(activity);
        physicsCaptionView.setTextSize(11.0f);
        physicsCaptionView.setTextColor(INK_SECONDARY);
        physicsCaptionView.setFontFeatureSettings("tnum");
        physicsCaptionView.setPadding(0, dp(activity, 4), 0, dp(activity, 2));
        physicsCard.addView(physicsCaptionView);

        legCoverageView = new TextView(activity);
        armCoverageView = new TextView(activity);
        jumpingHeightView = new TextView(activity);
        torsoCollisionView = new TextView(activity);
        legHeightView = new TextView(activity);

        legCoverageBar = new SpectrumBarView(activity);
        armCoverageBar = new SpectrumBarView(activity);
        jumpingHeightBar = new SpectrumBarView(activity);
        torsoCollisionBar = new SpectrumBarView(activity);
        legHeightBar = new SpectrumBarView(activity);

        // Row 1: 1. Leg Coverage Radius | 2. Arm Coverage Radius
        LinearLayout physRow1 = new LinearLayout(activity);
        physRow1.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams pr1Lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        pr1Lp.topMargin = dp(activity, 6);
        physRow1.setLayoutParams(pr1Lp);
        physRow1.addView(makeMetricTile(activity, en ? "LEG COVERAGE RADIUS" : "\u817f\u90e8\u8986\u76d6\u534a\u5f84", legCoverageView, legCoverageBar),
            chipLp(activity, 68, 0, 3));
        physRow1.addView(makeMetricTile(activity, en ? "ARM COVERAGE RADIUS" : "\u624b\u81c2\u8986\u76d6\u534a\u5f84", armCoverageView, armCoverageBar),
            chipLp(activity, 68, 3, 0));
        physicsCard.addView(physRow1);

        // Row 2: 3. Jumping Height | 4. Torso Collision
        LinearLayout physRow2 = new LinearLayout(activity);
        physRow2.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams pr2Lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        pr2Lp.topMargin = dp(activity, 6);
        physRow2.setLayoutParams(pr2Lp);
        physRow2.addView(makeMetricTile(activity, en ? "JUMPING HEIGHT" : "\u5f39\u8df3\u6478\u9ad8", jumpingHeightView, jumpingHeightBar),
            chipLp(activity, 68, 0, 3));
        physRow2.addView(makeMetricTile(activity, en ? "TORSO COLLISION" : "\u8eaf\u5e72\u5bf9\u6297\u503c", torsoCollisionView, torsoCollisionBar),
            chipLp(activity, 68, 3, 0));
        physicsCard.addView(physRow2);

        // Row 3: 5. Leg Length Based Height
        LinearLayout legHeightTile = makeMetricTile(
            activity,
            en ? "LEG LENGTH BASED HEIGHT" : "\u6709\u6548\u817f\u957f\u8eab\u9ad8",
            legHeightView,
            legHeightBar
        );
        LinearLayout.LayoutParams pr3Lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        pr3Lp.topMargin = dp(activity, 6);
        physicsCard.addView(legHeightTile, pr3Lp);

        updatePhysicsUI();
        container.addView(physicsCard);

        parent.addView(container);
    }

    /**
     * Emits ONLY genuinely modified fields. NEVER overwrites {@code height} with {@code legLengthBasedHeight}.
     */
    public void applyChanges(JSONObject changes) {
        try {
            if (this.strongerFoot != this.initialStrongerFoot) {
                changes.put("stronger_foot", this.strongerFoot);
            }
            if (this.weakFootUsage != this.initialWeakFootUsage) {
                changes.put("weak_foot_usage", this.weakFootUsage);
            }
            if (this.weakFootAccuracy != this.initialWeakFootAccuracy) {
                changes.put("weak_foot_accuracy", this.weakFootAccuracy);
            }
            if (this.height != this.initialHeight) {
                changes.put("height", this.height);
            }
            if (this.weight != this.initialWeight) {
                changes.put("weight", this.weight);
            }
            if (this.body != this.initialBody) {
                changes.put("body", this.body);
            }

            boolean modelChanged = isBodyModelChanged();
            if (modelChanged) {
                JSONObject bm = new JSONObject();
                bm.put("arm_length", this.armLength);
                bm.put("shoulder_width", this.shoulderWidth);
                bm.put("neck_length", this.neckLength);
                bm.put("chest_measurement", this.chestMeasurement);
                bm.put("neck_size", this.neckSize);
                bm.put("shoulder_height", this.shoulderHeight);
                bm.put("leg_length", this.legLength);
                bm.put("thigh_size", this.thighSize);
                bm.put("waist_size", this.waistSize);
                bm.put("arm_size", this.armSize);
                bm.put("calf_size", this.calfSize);
                changes.put("body_model", bm);
            }

            if (modelChanged || this.height != this.initialHeight) {
                computePhysics();
                JSONObject phys = new JSONObject();
                phys.put("leg_coverage_radius", this.legCoverageRadius);
                phys.put("arm_coverage_radius", this.armCoverageRadius);
                phys.put("jumping_height", this.jumpingHeight);
                phys.put("torso_collision", this.torsoCollision);
                phys.put("leg_length_based_height", this.legLengthBasedHeight);
                changes.put("physics", phys);
            }
        } catch (Exception e) {
            e.printStackTrace();
        }
    }

    // =========================================================================
    // Compact Custom Bar Views (eFHUB Tier Bar & Spectrum Physics Bar)
    // =========================================================================

    private static final class TierMeterView extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private float fraction = 0.5f;

        TierMeterView(Context context) {
            super(context);
            trackPaint.setColor(0xFF15294D);
            fillPaint.setColor(0xFFFFC700);
        }

        void setValue(int val, int tierColor) {
            this.fraction = Math.max(0.06f, Math.min(1.0f, (val + 0.5f) / 14.5f));
            this.fillPaint.setColor(tierColor);
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float r = h * 0.5f;
            rect.set(0f, 0f, w, h);
            canvas.drawRoundRect(rect, r, r, trackPaint);
            float fw = Math.max(h, w * fraction);
            rect.set(0f, 0f, fw, h);
            canvas.drawRoundRect(rect, r, r, fillPaint);
        }
    }

    private static final class SpectrumBarView extends View {
        private static final int[] EFHUB_SPECTRUM = new int[]{
            0xFF6A00FF, 0xFFB100FF, 0xFFFF2DAA, 0xFFFF4D4D, 0xFFFF6A00
        };
        private static final float[] EFHUB_STOPS = new float[]{
            0.0f, 0.30f, 0.60f, 0.85f, 1.0f
        };

        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private int percent = 50;

        SpectrumBarView(Context context) {
            super(context);
            trackPaint.setColor(0xFF15294D);
        }

        void setPercent(int pct) {
            int clamped = Math.max(2, Math.min(100, pct));
            if (this.percent != clamped) {
                this.percent = clamped;
                invalidate();
            }
        }

        @Override
        protected void onSizeChanged(int w, int h, int oldw, int oldh) {
            super.onSizeChanged(w, h, oldw, oldh);
            if (w > 0) {
                fillPaint.setShader(new LinearGradient(
                    0f, 0f, (float) w, 0f, EFHUB_SPECTRUM, EFHUB_STOPS, Shader.TileMode.CLAMP
                ));
            }
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float r = h * 0.5f;
            rect.set(0f, 0f, w, h);
            canvas.drawRoundRect(rect, r, r, trackPaint);
            float fw = Math.max(h, w * (percent / 100.0f));
            rect.set(0f, 0f, fw, h);
            canvas.drawRoundRect(rect, r, r, fillPaint);
        }
    }
}
