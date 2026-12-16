package org.efootballrevival.runtimeprobe;

import java.io.File;
import java.util.Locale;

/**
 * Safe JNI bridge to native Rust gateway & accelerator libraries:
 * tries unified {@code libhayo_gateway.so} (20 exports: Tier 1 + Tier 2A + Custom Hybrid Skills)
 * first, falling back to Tier 1 {@code libhayo_native.so} (11 exports) if needed.
 *
 * <p>All 20 {@code private static native} method names, parameter lists, and return types
 * match {@code hayo_rust/hayo_gateway/src/lib.rs} and {@code hayo_native/src/jni_bridge.rs} 1:1.
 * Public wrappers perform lazy thread-safe library loading and catch all {@link Throwable}s so
 * callers never crash with {@link UnsatisfiedLinkError} if a library or Tier 2A symbol is absent.
 */
public final class HayoNative {
    private static final String PRIMARY_LIB_NAME = "hayo_gateway";
    private static final String FALLBACK_LIB_NAME = "hayo_native";
    private static final Object LOAD_LOCK = new Object();

    public static final float SHOT_POWER_MULT_MIN = 1.0f;
    public static final float SHOT_POWER_MULT_MAX = 1.25f;

    public static final int SUPER_BLITZ_MODE_STANDARD = 0;
    public static final int SUPER_BLITZ_MODE_SUPER = 1;
    public static final int SUPER_BLITZ_MODE_MAX = 2;
    public static final int SUPER_BLITZ_MODE_DEFAULT = SUPER_BLITZ_MODE_SUPER;

    private static volatile boolean loadAttempted = false;
    private static volatile boolean available = false;
    private static volatile String loadedLibrary = "";
    private static volatile String loadError = "";

    private HayoNative() {
    }

    // =========================================================================
    // Exact 20 JNI Native Declarations (1:1 parity with hayo_gateway/src/lib.rs)
    // =========================================================================

    // --- Tier 1 (11 exports) ---

    private static native String nativeVersion();

    private static native String nativeGetLastError();

    private static native byte[] nativeExtractFace3D(String utocPath, String ucasPath, int faceId, int qualityMode);

    private static native String nativeExtractFace3DJson(
        String utocPath,
        String ucasPath,
        String faceKey,
        int maxTexDim,
        boolean includeHair
    );

    private static native String nativeInstallFaceHooks(String overridesJson);

    private static native String nativeUpdateFaceOverrides(String overridesJson);

    private static native String nativeGetHookStatus();

    private static native String nativeBenchmarkFace3D(String utocPath, String ucasPath, int faceId);

    private static native String nativeDecodeAppearance(byte[] appearanceBin, long cid);

    private static native byte[] nativePatchAppearance(byte[] appearanceBin, long cid, String fieldsJson);

    private static native String nativeParseBootsCatalog(byte[] bootsBin);

    // --- Tier 2A (6 exports) ---

    private static native String nativeDecodePesMsg(byte[] pesMsgBytes);

    private static native byte[] nativeEncodePesMsg(String jsonStr, boolean wrapEnvelope);

    private static native byte[] nativeExtractPortraitPng(String utocPath, String ucasPath, String portraitId);

    private static native String nativeInstallFps120Hooks(int targetFps);

    private static native String nativeSetTargetFps(int targetFps);

    private static native String nativeGetFps120Status();

    // --- Custom Hybrid Skills (3 exports) ---

    private static native String nativeInstallCustomSkills(String configJson);

    private static native String nativeUpdateCustomSkills(String configJson);

    private static native String nativeGetCustomSkillsStatus();

    // =========================================================================
    // Lazy Library Loader & Status
    // =========================================================================

    public static boolean isAvailable() {
        if (loadAttempted) {
            return available;
        }
        synchronized (LOAD_LOCK) {
            if (loadAttempted) {
                return available;
            }
            String primaryErr = "";
            try {
                System.loadLibrary(PRIMARY_LIB_NAME);
                available = true;
                loadedLibrary = PRIMARY_LIB_NAME;
                loadError = "";
            } catch (Throwable primaryFailure) {
                primaryErr = formatThrowable(primaryFailure);
                try {
                    System.loadLibrary(FALLBACK_LIB_NAME);
                    available = true;
                    loadedLibrary = FALLBACK_LIB_NAME;
                    loadError = "";
                } catch (Throwable fallbackFailure) {
                    available = false;
                    loadedLibrary = "";
                    loadError = PRIMARY_LIB_NAME + ": " + primaryErr
                        + " | " + FALLBACK_LIB_NAME + ": " + formatThrowable(fallbackFailure);
                }
            }
            loadAttempted = true;
            return available;
        }
    }

    public static String getLoadedLibrary() {
        if (!loadAttempted) {
            isAvailable();
        }
        return loadedLibrary;
    }

    public static String getLoadError() {
        if (!loadAttempted) {
            isAvailable();
        }
        return loadError;
    }

    // =========================================================================
    // Tier 1 Safe Public Static Wrappers (Java & Chaquopy Python Callers)
    // =========================================================================

    public static String version() {
        if (!isAvailable()) {
            return null;
        }
        try {
            return nativeVersion();
        } catch (Throwable t) {
            return null;
        }
    }

    public static String getLastError() {
        if (!isAvailable()) {
            return loadError;
        }
        try {
            String err = nativeGetLastError();
            return err == null ? "" : err;
        } catch (Throwable t) {
            return formatThrowable(t);
        }
    }

    public static byte[] extractFace3D(String utocPath, String ucasPath, int faceId, int qualityMode) {
        if (!isAvailable() || isBlank(utocPath) || isBlank(ucasPath) || faceId <= 0) {
            return null;
        }
        try {
            return nativeExtractFace3D(utocPath, ucasPath, faceId, qualityMode);
        } catch (Throwable t) {
            return null;
        }
    }

    public static String extractFace3DJson(
        String utocPath,
        String ucasPath,
        String faceKey,
        int maxTexDim,
        boolean includeHair
    ) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        if (isBlank(utocPath) || isBlank(ucasPath) || isBlank(faceKey)) {
            return errorJson("utocPath, ucasPath, and faceKey must be non-empty");
        }
        try {
            String out = nativeExtractFace3DJson(utocPath, ucasPath, faceKey, maxTexDim, includeHair);
            return out != null ? out : errorJson("nativeExtractFace3DJson returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String installFaceHooks(String overridesJson) {
        return tryInstallHooksFromJson(overridesJson);
    }

    /**
     * Bridge method callable from Python via {@code java.jclass("org.efootballrevival.runtimeprobe.HayoNative")}.
     */
    public static String tryInstallHooksFromJson(String overridesJson) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        String payload = overridesJson == null ? "{}" : overridesJson;
        try {
            String out = nativeInstallFaceHooks(payload);
            return out != null ? out : errorJson("nativeInstallFaceHooks returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String updateFaceOverrides(String overridesJson) {
        return tryUpdateOverridesFromJson(overridesJson);
    }

    /**
     * Wait-free override table swap callable from Java or Chaquopy Python.
     */
    public static String tryUpdateOverridesFromJson(String overridesJson) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        String payload = overridesJson == null ? "{}" : overridesJson;
        try {
            String out = nativeUpdateFaceOverrides(payload);
            return out != null ? out : errorJson("nativeUpdateFaceOverrides returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String getHookStatus() {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        try {
            String out = nativeGetHookStatus();
            return out != null ? out : errorJson("nativeGetHookStatus returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String benchmarkFace3D(String utocPath, String ucasPath, int faceId) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        if (isBlank(utocPath) || isBlank(ucasPath) || faceId <= 0) {
            return errorJson("utocPath, ucasPath, and positive faceId are required");
        }
        try {
            String out = nativeBenchmarkFace3D(utocPath, ucasPath, faceId);
            return out != null ? out : errorJson("nativeBenchmarkFace3D returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String decodeAppearance(byte[] appearanceBin, long cid) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        if (appearanceBin == null || appearanceBin.length == 0 || cid <= 0L) {
            return errorJson("Valid appearanceBin and positive cid are required");
        }
        try {
            String out = nativeDecodeAppearance(appearanceBin, cid);
            return out != null ? out : errorJson("nativeDecodeAppearance returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static byte[] patchAppearance(byte[] appearanceBin, long cid, String fieldsJson) {
        if (!isAvailable() || appearanceBin == null || appearanceBin.length == 0 || cid <= 0L || fieldsJson == null) {
            return null;
        }
        try {
            return nativePatchAppearance(appearanceBin, cid, fieldsJson);
        } catch (Throwable t) {
            return null;
        }
    }

    public static String parseBootsCatalog(byte[] bootsBin) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        if (bootsBin == null || bootsBin.length == 0) {
            return errorJson("Valid bootsBin is required");
        }
        try {
            String out = nativeParseBootsCatalog(bootsBin);
            return out != null ? out : errorJson("nativeParseBootsCatalog returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    // =========================================================================
    // Tier 2A Safe Public Static Wrappers (PesMsg, Portraits, 120 FPS)
    // =========================================================================

    public static String decodePesMsg(byte[] pesMsgBytes) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        if (pesMsgBytes == null || pesMsgBytes.length == 0) {
            return errorJson("Valid pesMsgBytes is required");
        }
        try {
            String out = nativeDecodePesMsg(pesMsgBytes);
            return out != null ? out : errorJson("nativeDecodePesMsg returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static byte[] encodePesMsg(String jsonStr, boolean wrapEnvelope) {
        if (!isAvailable() || isBlank(jsonStr)) {
            return null;
        }
        try {
            return nativeEncodePesMsg(jsonStr, wrapEnvelope);
        } catch (Throwable t) {
            return null;
        }
    }

    public static byte[] extractPortraitPng(String utocPath, String ucasPath, String portraitId) {
        return tryExtractPortraitPng(utocPath, ucasPath, portraitId);
    }

    /**
     * Rust portrait extraction bridge for Java and Chaquopy Python ({@code editor_portraits}).
     */
    public static byte[] tryExtractPortraitPng(String utocPath, String ucasPath, String portraitId) {
        if (!isAvailable() || isBlank(utocPath) || isBlank(ucasPath) || isBlank(portraitId)) {
            return null;
        }
        try {
            return nativeExtractPortraitPng(utocPath, ucasPath, portraitId);
        } catch (Throwable t) {
            return null;
        }
    }

    public static String installFps120Hooks(int targetFps) {
        return tryInstallFps120Hooks(targetFps);
    }

    /**
     * Rust 120 FPS hook installer bridge for Java and Chaquopy Python ({@code fps120_runtime}).
     */
    public static String tryInstallFps120Hooks(int targetFps) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        try {
            String out = nativeInstallFps120Hooks(targetFps);
            return out != null ? out : errorJson("nativeInstallFps120Hooks returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String setTargetFps(int targetFps) {
        return trySetTargetFps(targetFps);
    }

    public static String trySetTargetFps(int targetFps) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        try {
            String out = nativeSetTargetFps(targetFps);
            return out != null ? out : errorJson("nativeSetTargetFps returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String getFps120Status() {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        try {
            String out = nativeGetFps120Status();
            return out != null ? out : errorJson("nativeGetFps120Status returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    // =========================================================================
    // Custom Hybrid Skills Safe Public Static Wrappers
    // =========================================================================

    public static String installCustomSkills(String configJson) {
        return tryInstallCustomSkills(configJson);
    }

    /**
     * Installs ARM64 Custom Hybrid Skills hooks ({@code MatchPlayerParam::HasSkill},
     * {@code ComputeShotPower_FinalClamp}, and shared {@code GetLocalizedText}).
     */
    public static String tryInstallCustomSkills(String configJson) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        String payload = configJson == null ? "{}" : configJson;
        try {
            String out = nativeInstallCustomSkills(payload);
            return out != null ? out : errorJson("nativeInstallCustomSkills returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String updateCustomSkills(String configJson) {
        return tryUpdateCustomSkills(configJson);
    }

    /**
     * Wait-free hot-update of Custom Hybrid Skills rules and Omega Finisher shot power multiplier.
     */
    public static String tryUpdateCustomSkills(String configJson) {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        String payload = configJson == null ? "{}" : configJson;
        try {
            String out = nativeUpdateCustomSkills(payload);
            return out != null ? out : errorJson("nativeUpdateCustomSkills returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static String getCustomSkillsStatus() {
        if (!isAvailable()) {
            return unavailableJson("native library unavailable: " + loadError);
        }
        try {
            String out = nativeGetCustomSkillsStatus();
            return out != null ? out : errorJson("nativeGetCustomSkillsStatus returned null");
        } catch (Throwable t) {
            return errorJson(formatThrowable(t));
        }
    }

    public static float clampShotPowerMult(float mult) {
        if (Float.isNaN(mult) || Float.isInfinite(mult)) {
            return SHOT_POWER_MULT_MIN;
        }
        if (mult < SHOT_POWER_MULT_MIN) {
            return SHOT_POWER_MULT_MIN;
        }
        if (mult > SHOT_POWER_MULT_MAX) {
            return SHOT_POWER_MULT_MAX;
        }
        return mult;
    }

    public static String buildCustomSkillsConfigJson(float shotPowerMult) {
        float clamped = clampShotPowerMult(shotPowerMult);
        return String.format(
            Locale.US,
            "{\"enabled\":true,\"enable_shot_hook\":true,\"enable_text_overrides\":true,\"shot_power_mult\":%.2f}",
            clamped
        );
    }

    public static int clampSuperBlitzMode(int mode) {
        if (mode == SUPER_BLITZ_MODE_STANDARD
            || mode == SUPER_BLITZ_MODE_SUPER
            || mode == SUPER_BLITZ_MODE_MAX) {
            return mode;
        }
        return SUPER_BLITZ_MODE_DEFAULT;
    }

    /**
     * Resolves saved Super Blitz preset with automatic migration from legacy v42b preferences
     * (which stored only {@code shot_power_mult} without {@code blitz_mode}) to {@link #SUPER_BLITZ_MODE_SUPER}.
     */
    public static int resolveSuperBlitzMode(boolean hasBlitzModeKey, int storedMode) {
        if (!hasBlitzModeKey) {
            return SUPER_BLITZ_MODE_DEFAULT;
        }
        return clampSuperBlitzMode(storedMode);
    }

    public static float superBlitzShotPowerMult(int mode) {
        int safeMode = clampSuperBlitzMode(mode);
        if (safeMode == SUPER_BLITZ_MODE_STANDARD) {
            return 1.0f;
        }
        if (safeMode == SUPER_BLITZ_MODE_MAX) {
            return 1.08f;
        }
        return 1.05f;
    }

    /**
     * Builds exact JSON payload matching {@code hayo_hooks/src/skill_hooks.rs} Super Blitz Curler fields:
     * <ul>
     *   <li>{@code 0} (Standard): pure 8x Show Time stack, vanilla ball physics</li>
     *   <li>{@code 1} (Super Blitz — Default/Recommended): 20% gauge, +12m range, 2.5x dip, 1.45x curve, 0.30 dispersion, 1.05x power</li>
     *   <li>{@code 2} (Max Curve + Dip): 20% gauge, +14m range, 2.85x dip, 1.65x curve, 0.25 dispersion, 1.08x power</li>
     * </ul>
     */
    public static String buildSuperBlitzConfigJson(int mode) {
        int safeMode = clampSuperBlitzMode(mode);
        if (safeMode == SUPER_BLITZ_MODE_STANDARD) {
            return "{\"enabled\":true,\"enable_shot_hook\":true,\"enable_text_overrides\":true,"
                + "\"blitz_enabled\":false,\"blitz_trigger_gauge\":0.50,\"blitz_range_bonus\":4.0,"
                + "\"blitz_topspin_mult\":1.00,\"blitz_sidespin_mult\":1.00,\"blitz_spin_clamp\":8.5,"
                + "\"blitz_elev_mult\":1.00,\"shot_dispersion_mult\":1.00,\"shot_power_mult\":1.00}";
        }
        if (safeMode == SUPER_BLITZ_MODE_MAX) {
            return "{\"enabled\":true,\"enable_shot_hook\":true,\"enable_text_overrides\":true,"
                + "\"blitz_enabled\":true,\"blitz_trigger_gauge\":0.20,\"blitz_range_bonus\":14.0,"
                + "\"blitz_topspin_mult\":2.85,\"blitz_sidespin_mult\":1.65,\"blitz_spin_clamp\":15.0,"
                + "\"blitz_elev_mult\":1.10,\"shot_dispersion_mult\":0.25,\"shot_power_mult\":1.08}";
        }
        return "{\"enabled\":true,\"enable_shot_hook\":true,\"enable_text_overrides\":true,"
            + "\"blitz_enabled\":true,\"blitz_trigger_gauge\":0.20,\"blitz_range_bonus\":12.0,"
            + "\"blitz_topspin_mult\":2.50,\"blitz_sidespin_mult\":1.45,\"blitz_spin_clamp\":13.5,"
            + "\"blitz_elev_mult\":1.15,\"shot_dispersion_mult\":0.30,\"shot_power_mult\":1.05}";
    }

    // =========================================================================
    // Active / Stock pc3700_mobile_and.{utoc,ucas} Path Resolution
    // Matches face_editor_backend.py (_active_pc3700_paths -> _stock_pc3700_paths)
    // =========================================================================

    public static String[] resolvePc3700Paths(File filesDir) {
        if (filesDir == null || !filesDir.isDirectory()) {
            return null;
        }
        // 1. Exact active writable assetpack path (receives user texture edits & autofixes)
        File activeDir = new File(filesDir, "assetpacks/pad_ff_09/311010106/311010101/assets");
        String[] pair = checkContainerPair(activeDir);
        if (pair != null) {
            return pair;
        }
        // 2. Fallback scan of assetpacks/pad_ff_09/*/*/assets in case versionCode subdir differs
        File padRoot = new File(filesDir, "assetpacks/pad_ff_09");
        if (padRoot.isDirectory()) {
            File[] versionDirs = padRoot.listFiles();
            if (versionDirs != null) {
                for (int i = 0; i < versionDirs.length; i++) {
                    File vd = versionDirs[i];
                    if (vd == null || !vd.isDirectory()) {
                        continue;
                    }
                    File[] subDirs = vd.listFiles();
                    if (subDirs == null) {
                        continue;
                    }
                    for (int j = 0; j < subDirs.length; j++) {
                        File sd = subDirs[j];
                        if (sd != null && sd.isDirectory()) {
                            pair = checkContainerPair(new File(sd, "assets"));
                            if (pair != null) {
                                return pair;
                            }
                        }
                    }
                }
            }
        }
        // 3. Stock master container under embedded-gateway/custom-resources/legends-v10
        File stockDir = new File(filesDir, "embedded-gateway/custom-resources/legends-v10");
        return checkContainerPair(stockDir);
    }

    private static String[] checkContainerPair(File dir) {
        if (dir == null || !dir.isDirectory()) {
            return null;
        }
        File utoc = new File(dir, "pc3700_mobile_and.utoc");
        File ucas = new File(dir, "pc3700_mobile_and.ucas");
        if (utoc.isFile() && utoc.length() > 0L && ucas.isFile() && ucas.length() > 0L) {
            return new String[]{utoc.getAbsolutePath(), ucas.getAbsolutePath()};
        }
        return null;
    }

    private static boolean isBlank(String s) {
        return s == null || s.trim().isEmpty();
    }

    private static String formatThrowable(Throwable t) {
        if (t == null) {
            return "unknown error";
        }
        String msg = t.getMessage();
        return t.getClass().getSimpleName() + (msg != null && !msg.isEmpty() ? (": " + msg) : "");
    }

    private static String errorJson(String msg) {
        return "{\"ok\":false,\"error\":\"" + escapeJson(msg) + "\"}";
    }

    private static String unavailableJson(String msg) {
        return "{\"ok\":false,\"available\":false,\"installed\":false,\"error\":\"" + escapeJson(msg) + "\"}";
    }

    static String escapeJson(String s) {
        if (s == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(s.length() + 8);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '\\':
                    sb.append("\\\\");
                    break;
                case '"':
                    sb.append("\\\"");
                    break;
                case '\n':
                    sb.append("\\n");
                    break;
                case '\r':
                    sb.append("\\r");
                    break;
                case '\t':
                    sb.append("\\t");
                    break;
                default:
                    if (c < 0x20) {
                        sb.append(' ');
                    } else {
                        sb.append(c);
                    }
                    break;
            }
        }
        return sb.toString();
    }
}
