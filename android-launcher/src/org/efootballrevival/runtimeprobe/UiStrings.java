package org.efootballrevival.runtimeprobe;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class UiStrings {
    private static final List<Template> TEMPLATES;
    private static final Map<String, String> WORDS;
    private static volatile boolean english;

    static {
        LinkedHashMap<String, String> map = new LinkedHashMap<String, String>();
        WORDS = map;
        ArrayList<Template> list = new ArrayList<Template>();
        TEMPLATES = list;
        UiStringsData.fill(map);
        UiStringsData.templates(list);
        english = true;
    }

    private UiStrings() {
    }

    public static String language() {
        return english ? "en" : "zh-CN";
    }

    public static void setLanguage(String str) {
        english = !"zh-CN".equals(str);
    }

    public static boolean isEnglish() {
        return english;
    }

    public static String[] labels(String[] strArr) {
        String[] copy = strArr.clone();
        for (int i = 0; i < copy.length; i++) {
            copy[i] = t(copy[i]);
        }
        return copy;
    }

    public static String f(String str, Object... objArr) {
        return String.format(Locale.ROOT, t(str), objArr);
    }

    public static String t(String str) {
        return english ? translate(str, 0) : str;
    }

    private static String translate(String str, int depth) {
        if (str == null || str.isEmpty() || depth > 6) {
            return str;
        }
        String direct = WORDS.get(str);
        if (direct != null) {
            return direct;
        }
        Iterator<Template> it = TEMPLATES.iterator();
        while (it.hasNext()) {
            Template tpl = it.next();
            Matcher matcher = tpl.pattern.matcher(str);
            if (!matcher.matches()) {
                continue;
            }
            int count = matcher.groupCount();
            Object[] args = new Object[count];
            for (int i = 0; i < count; i++) {
                String g = matcher.group(i + 1);
                args[i] = tpl.raw ? g : translate(g, depth + 1);
            }
            return String.format(Locale.ROOT, tpl.output, args);
        }
        String[] seps = new String[]{"\n", "  \u2192  ", " / ", " \u00b7 ", "\u3001"};
        for (int i = 0; i < seps.length; i++) {
            String sep = seps[i];
            if (!str.contains(sep)) {
                continue;
            }
            String[] parts = str.split(Pattern.quote(sep), -1);
            StringBuilder sb = new StringBuilder();
            for (int j = 0; j < parts.length; j++) {
                if (j > 0) {
                    sb.append(sep.equals("\u3001") ? ", " : sep);
                }
                sb.append(translate(parts[j], depth + 1));
            }
            return sb.toString();
        }
        return str;
    }

    static final class Template {
        final String output;
        final Pattern pattern;
        final boolean raw;

        Template(String patternStr, String outputStr, boolean rawGroups) {
            this.pattern = Pattern.compile(patternStr, Pattern.DOTALL);
            this.output = outputStr;
            this.raw = rawGroups;
        }
    }
}
