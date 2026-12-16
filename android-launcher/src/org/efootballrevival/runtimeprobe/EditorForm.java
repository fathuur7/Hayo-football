package org.efootballrevival.runtimeprobe;

import java.util.ArrayList;

public final class EditorForm {
    public static final int DEFAULT_LEVEL_CAP = 40;
    public static final int MAX_LEVEL_LIMIT = 150;
    public static final int MAX_SKILL_SLOTS = 100;

    private static final int[] POSITION_TO_APTITUDE = new int[]{
        12, 9, 10, 11, 5, 6, 7, 8, 4, 2, 3, 1, 0
    };

    private EditorForm() {
    }

    private static String loc(String en, String zh) {
        return UiStrings.isEnglish() ? en : zh;
    }

    public static int aptitudeIndexForPosition(int position) {
        if (position < 0 || position > 12) {
            throw new IllegalArgumentException(loc(
                "Main position out of range",
                "\u4e3b\u4f4d\u7f6e\u8d85\u51fa\u8303\u56f4"
            ));
        }
        return POSITION_TO_APTITUDE[position];
    }

    public static int nextAptitude(int current, boolean isMainPosition) {
        if (current < 0 || current > 2) {
            throw new IllegalArgumentException(loc(
                "Position familiarity out of range",
                "\u719f\u7ec3\u72b6\u6001\u8d85\u51fa\u8303\u56f4"
            ));
        }
        if (isMainPosition) {
            return 2;
        }
        return (current + 1) % 3;
    }

    public static int number(String raw, int min, int max, String label) {
        String trimmed = raw == null ? "" : raw.trim();
        String safeLabel = label == null ? "" : UiStrings.t(label);
        if (!trimmed.matches("[0-9]{1,3}")) {
            throw new IllegalArgumentException(
                UiStrings.isEnglish()
                    ? (safeLabel.isEmpty() ? "Enter a whole number" : safeLabel + " must be a whole number")
                    : (safeLabel + "\u8bf7\u8f93\u5165\u6574\u6570")
            );
        }
        int parsed = Integer.parseInt(trimmed);
        if (parsed < min || parsed > max) {
            throw new IllegalArgumentException(
                UiStrings.isEnglish()
                    ? ((safeLabel.isEmpty() ? "Value" : safeLabel) + " range is " + min + " - " + max)
                    : (safeLabel + "\u8303\u56f4\u4e3a " + min + "\uff5e" + max)
            );
        }
        return parsed;
    }

    public static int shift(String raw, int delta) {
        String abilityLabel = loc("Attribute", "\u80fd\u529b");
        long shifted = (long) number(raw, 0, 127, abilityLabel) + (long) delta;
        return (int) Math.max(0L, Math.min(127L, shifted));
    }

    /**
     * Calibrated stat tier badge fill colors aligned with UCL / EA FC 25 Broadcast:
     * <70 muted crimson, 70-79 warm amber, 80-89 emerald, 90-99 sky cyan, >=100 electric cyan.
     */
    public static int abilityColor(int value) {
        if (value < 70) {
            return 0xFFD94A54;
        }
        if (value < 80) {
            return 0xFFF59E0B;
        }
        if (value < 90) {
            return 0xFF22C55E;
        }
        if (value < 100) {
            return 0xFF38BDF8;
        }
        return 0xFF00D4FF;
    }

    public static int abilityTextColor(int value) {
        return value < 70 ? 0xFFEEF5FF : 0xFF040A18;
    }

    /**
     * Exact eFHUB 0..14 player model proportion tier fill colors:
     * <=4 red, 5..8 amber yellow, 9..11 bright green, >=12 cyan-mint.
     */
    public static int modelTierColor(int value) {
        if (value >= 12) {
            return 0xFF00FFD2;
        }
        if (value >= 9) {
            return 0xFF5CFF00;
        }
        if (value >= 5) {
            return 0xFFFFC700;
        }
        return 0xFFFF0000;
    }

    public static int modelTierTextColor(int value) {
        return 0xFF040A18;
    }

    public static String weakFootUsageLabel(int value, boolean english) {
        switch (value) {
            case 0:
                return english ? "Almost Never" : "\u6781\u5c11";
            case 1:
                return english ? "Rarely" : "\u8f83\u5c11";
            case 2:
                return english ? "Occasionally" : "\u5076\u5c14";
            case 3:
                return english ? "Regularly" : "\u7ecf\u5e38";
            default:
                return String.valueOf(value);
        }
    }

    public static String weakFootAccuracyLabel(int value, boolean english) {
        switch (value) {
            case 0:
                return english ? "Low" : "\u8f83\u4f4e";
            case 1:
                return english ? "Medium" : "\u4e2d\u7b49";
            case 2:
                return english ? "High" : "\u8f83\u9ad8";
            case 3:
                return english ? "Very High" : "\u6781\u9ad8";
            default:
                return String.valueOf(value);
        }
    }

    public static String bodyModelFieldLabel(String key, boolean english) {
        if (key == null) {
            return "";
        }
        if ("arm_length".equals(key)) {
            return english ? "Arm Length" : "\u624b\u81c2\u957f\u5ea6";
        }
        if ("shoulder_width".equals(key)) {
            return english ? "Shoulder Width" : "\u80a9\u5bbd";
        }
        if ("neck_length".equals(key)) {
            return english ? "Neck Length" : "\u9888\u90e8\u957f\u5ea6";
        }
        if ("chest_measurement".equals(key)) {
            return english ? "Chest Measurement" : "\u80f8\u56f4";
        }
        if ("neck_size".equals(key)) {
            return english ? "Neck Size" : "\u9888\u56f4";
        }
        if ("shoulder_height".equals(key)) {
            return english ? "Shoulder Height" : "\u80a9\u9ad8";
        }
        if ("leg_length".equals(key)) {
            return english ? "Leg Length" : "\u817f\u957f";
        }
        if ("thigh_size".equals(key)) {
            return english ? "Thigh Size" : "\u5927\u817f\u56f4\u5ea6";
        }
        if ("waist_size".equals(key)) {
            return english ? "Waist Size" : "\u8170\u56f4";
        }
        if ("arm_size".equals(key)) {
            return english ? "Arm Size" : "\u624b\u81c2\u56f4\u5ea6";
        }
        if ("calf_size".equals(key)) {
            return english ? "Calf Size" : "\u5c0f\u817f\u56f4\u5ea6";
        }
        return key;
    }

    public static int careerCost(int count) {
        if (count < 0 || count > 1000) {
            throw new IllegalArgumentException(loc(
                "Allocation count out of range",
                "\u57f9\u517b\u6b21\u6570\u8d85\u51fa\u8303\u56f4"
            ));
        }
        int tier = count / 4;
        int stepCost = tier + 1;
        return (tier * 2 * stepCost) + ((count % 4) * stepCost);
    }

    public static int allocationTarget(int current, int desired, int remainingBudget) {
        if (current < 0 || current > 1000 || remainingBudget < 0) {
            throw new IllegalArgumentException(loc(
                "Invalid progression draft state",
                "\u57f9\u517b\u8349\u7a3f\u683c\u5f0f\u5f02\u5e38"
            ));
        }
        int target = Math.max(0, Math.min(1000, desired));
        if (target <= current) {
            return target;
        }
        int maxSpend = careerCost(current) + remainingBudget;
        while (target > current && careerCost(target) > maxSpend) {
            target--;
        }
        return target;
    }

    public static int allocationMaximum(int current, int totalBudget, int statHeadroom) {
        if (current < 0 || current > 1000 || totalBudget < 0 || statHeadroom < 0) {
            throw new IllegalArgumentException(loc(
                "Invalid progression scale state",
                "\u57f9\u517b\u523b\u5ea6\u683c\u5f0f\u5f02\u5e38"
            ));
        }
        int ceiling = Math.min(1000, statHeadroom);
        int maxCount = 0;
        while (maxCount < ceiling) {
            int next = maxCount + 1;
            if (careerCost(next) > totalBudget) {
                break;
            }
            maxCount = next;
        }
        return Math.max(current, maxCount);
    }

    public static int remaining(int baseBudget, int initialLevel, int level, int limit, int[] counts) {
        if (baseBudget < 0
            || initialLevel < 1
            || level < initialLevel
            || level > limit
            || limit > 1000
            || counts == null
            || counts.length != 10) {
            throw new IllegalArgumentException(loc(
                "Invalid progression draft state",
                "\u57f9\u517b\u8349\u7a3f\u683c\u5f0f\u5f02\u5e38"
            ));
        }
        int balance = baseBudget + ((level - initialLevel) * 2);
        for (int i = 0; i < counts.length; i++) {
            balance -= careerCost(counts[i]);
        }
        return balance;
    }

    public static int nextLevel(int current, int limit) {
        if (current < 1 || current > limit || limit > 1000) {
            throw new IllegalArgumentException(loc(
                "Invalid level value",
                "\u7b49\u7ea7\u683c\u5f0f\u5f02\u5e38"
            ));
        }
        return Math.min(limit, current + 1);
    }

    public static int levelLimit(String raw, int level) {
        return levelLimit(raw, level, DEFAULT_LEVEL_CAP, level);
    }

    public static int levelLimit(String raw, int level, int levelCap) {
        return levelLimit(raw, level, levelCap, level);
    }

    /**
     * Preserves the live unlocked level limit behavior (range 1..150, graceful fallback to initialLimit).
     */
    public static int levelLimit(String raw, int level, int levelCap, int fallbackLimit) {
        try {
            int parsed = Integer.parseInt(raw.trim());
            if (parsed < 1) {
                return 1;
            }
            if (parsed > MAX_LEVEL_LIMIT) {
                return MAX_LEVEL_LIMIT;
            }
            return parsed;
        } catch (Exception ignored) {
            int safe = fallbackLimit;
            if (safe < 1) {
                safe = 1;
            }
            if (safe > MAX_LEVEL_LIMIT) {
                safe = MAX_LEVEL_LIMIT;
            }
            return safe;
        }
    }

    public static int developmentAbility(int baseVal, int oldVal, int added) {
        if (baseVal < 0 || baseVal > 127 || oldVal < 0 || oldVal > 127 || added < 0) {
            throw new IllegalArgumentException(loc(
                "Invalid attribute progression value",
                "\u57f9\u517b\u80fd\u529b\u683c\u5f0f\u5f02\u5e38"
            ));
        }
        int ceiling = Math.max(105, Math.max(baseVal, oldVal));
        return Math.min(ceiling, baseVal + added);
    }

    public static int[] skills(int[] selectedIndices, int[] catalogIds) {
        if (selectedIndices == null || selectedIndices.length > MAX_SKILL_SLOTS) {
            throw new IllegalArgumentException(loc(
                "Too many additional skills selected",
                "\u9644\u52a0\u6280\u80fd\u6570\u91cf\u8d85\u51fa\u4e0a\u9650"
            ));
        }
        ArrayList<Integer> out = new ArrayList<Integer>();
        for (int i = 0; i < selectedIndices.length; i++) {
            int sel = selectedIndices[i];
            if (sel == 0) {
                continue;
            }
            if (catalogIds == null || sel < 0 || sel > catalogIds.length) {
                throw new IllegalArgumentException(loc(
                    "Skill selection changed; please reselect",
                    "\u6280\u80fd\u9009\u62e9\u5df2\u53d8\u5316"
                ));
            }
            int skillId = catalogIds[sel - 1];
            if (out.contains(Integer.valueOf(skillId))) {
                throw new IllegalArgumentException(loc(
                    "Duplicate additional skill; choose distinct skills per slot",
                    "\u9644\u52a0\u6280\u80fd\u91cd\u590d\uff0c\u8bf7\u4e3a\u6bcf\u69fd\u9009\u62e9\u4e0d\u540c\u6280\u80fd"
                ));
            }
            out.add(Integer.valueOf(skillId));
        }
        int[] result = new int[out.size()];
        for (int i = 0; i < out.size(); i++) {
            result[i] = out.get(i).intValue();
        }
        return result;
    }

    public static String boosterPreset(int index) {
        if (index < 0 || index > 3) {
            throw new IllegalArgumentException(loc(
                "Booster selection changed",
                "\u589e\u80fd\u9009\u62e9\u5df2\u53d8\u5316"
            ));
        }
        return new String[]{null, "epic", "epic101", "none"}[index];
    }
}
