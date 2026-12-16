package org.efootballrevival.runtimeprobe;

import android.app.ActivityManager;
import android.content.Context;
import android.content.pm.ConfigurationInfo;
import android.graphics.Bitmap;
import android.opengl.GLES20;
import android.opengl.GLSurfaceView;
import android.opengl.GLUtils;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewParent;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.nio.ShortBuffer;
import java.util.zip.DataFormatException;
import java.util.zip.Inflater;

import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/**
 * Interactive OpenGL ES 2.0 3D head & hair preview view consuming the F3D1
 * binary mesh contract (PREVIEW_3D_CONTRACT.md) with real-time GLSL tone
 * feedback, studio 3-point lighting, clay sculpture fallback, and Low-Gfx
 * toggle.
 */
public final class Face3DPreviewView extends GLSurfaceView implements GLSurfaceView.Renderer {

    // Verified F3D1 binary mesh contract constants
    public static final int F3D1_MAGIC_0 = 'F';
    public static final int F3D1_MAGIC_1 = '3';
    public static final int F3D1_MAGIC_2 = 'D';
    public static final int F3D1_MAGIC_3 = '1';
    public static final int F3D1_VERSION = 1;
    public static final int F3D1_HEADER_BYTES = 32;
    public static final int F3D1_VERTEX_FLOATS = 8;
    public static final int F3D1_VERTEX_STRIDE_BYTES = 32;
    public static final int F3D1_MAX_VERTICES = 65535;
    public static final int F3D1_MAX_UNCOMPRESSED_BYTES = 8 * 1024 * 1024;

    public static final int FLAG_COOKED_NORMALS = 0x01;
    public static final int FLAG_LOD1 = 0x02;
    public static final int FLAG_ATLAS_2048_BUG = 0x04;

    // Verified studio camera framing & preset constants (PREVIEW_3D_CONTRACT.md §3.5)
    public static final float DEFAULT_YAW_DEG = 0.0f;
    public static final float DEFAULT_PITCH_DEG = 5.0f;
    public static final float DEFAULT_ZOOM = 1.0f;
    public static final float MIN_PITCH_DEG = -35.0f;
    public static final float MAX_PITCH_DEG = 35.0f;
    public static final float MIN_ZOOM = 0.75f;
    public static final float MAX_ZOOM = 1.80f;
    public static final float CAMERA_FOV_Y_DEG = 36.0f;
    public static final float CAMERA_EYE_Y = 0.10f;
    public static final float CAMERA_EYE_Z_BASE = 3.15f;
    public static final float CAMERA_TARGET_Y = 0.10f;
    public static final float CAMERA_NEAR_Z = 0.10f;
    public static final float CAMERA_FAR_Z = 20.0f;

    public static final int PRESET_FRONT = 0;
    public static final int PRESET_THREE_QUARTER = 1;
    public static final int PRESET_SIDE = 2;
    public static final int PRESET_RESET = 3;

    // Obsidian studio backdrop #0E121B
    private static final float CLEAR_R = 14.0f / 255.0f;
    private static final float CLEAR_G = 18.0f / 255.0f;
    private static final float CLEAR_B = 27.0f / 255.0f;

    // Clay sculpture fallback albedos
    private static final float CLAY_FACE_R = 0.76f;
    private static final float CLAY_FACE_G = 0.71f;
    private static final float CLAY_FACE_B = 0.66f;
    private static final float CLAY_HAIR_R = 0.28f;
    private static final float CLAY_HAIR_G = 0.27f;
    private static final float CLAY_HAIR_B = 0.29f;
    private static final float CLAY_LASH_R = 0.14f;
    private static final float CLAY_LASH_G = 0.13f;
    private static final float CLAY_LASH_B = 0.14f;

    private static final String VERTEX_SHADER_SRC =
        "attribute vec3 aPosition;\n"
        + "attribute vec3 aNormal;\n"
        + "attribute vec2 aTexCoord;\n"
        + "uniform mat4 uMvpMatrix;\n"
        + "uniform mat3 uNormalMatrix;\n"
        + "uniform vec2 uUvScale;\n"
        + "uniform vec2 uUvOffset;\n"
        + "varying vec3 vNormal;\n"
        + "varying vec2 vTexCoord;\n"
        + "void main() {\n"
        + "    gl_Position = uMvpMatrix * vec4(aPosition, 1.0);\n"
        + "    vec3 nrm = uNormalMatrix * aNormal;\n"
        + "    float nLen = length(nrm);\n"
        + "    vNormal = nLen > 0.0001 ? (nrm / nLen) : vec3(0.0, 0.0, 1.0);\n"
        + "    vTexCoord = aTexCoord * uUvScale + uUvOffset;\n"
        + "}\n";

    private static final String FRAGMENT_SHADER_SRC =
        "#ifdef GL_FRAGMENT_PRECISION_HIGH\n"
        + "precision highp float;\n"
        + "#else\n"
        + "precision mediump float;\n"
        + "#endif\n"
        + "uniform sampler2D uTexture;\n"
        + "uniform float uHasTexture;\n"
        + "uniform float uTwoSided;\n"
        + "uniform float uAlphaCutoff;\n"
        + "uniform vec3 uClayColor;\n"
        + "uniform vec4 uTone;\n"
        + "varying vec3 vNormal;\n"
        + "varying vec2 vTexCoord;\n"
        + "vec3 applyTone(vec3 rgb, vec4 tone) {\n"
        + "    float cGain = 1.0 + tone.y * 0.65;\n"
        + "    float bShift = tone.x * (96.0 / 255.0);\n"
        + "    vec3 wOff = vec3(tone.z * (34.0 / 255.0),\n"
        + "                     tone.z * (8.0 / 255.0),\n"
        + "                    -tone.z * (34.0 / 255.0));\n"
        + "    vec3 mid = vec3(128.0 / 255.0);\n"
        + "    vec3 c = clamp((rgb - mid) * cGain + mid + vec3(bShift) + wOff, 0.0, 1.0);\n"
        + "    float luma = dot(c, vec3(54.0 / 256.0, 183.0 / 256.0, 19.0 / 256.0));\n"
        + "    c = clamp(vec3(luma) + (c - vec3(luma)) * (1.0 + tone.w), 0.0, 1.0);\n"
        + "    return c;\n"
        + "}\n"
        + "void main() {\n"
        + "    vec3 baseColor;\n"
        + "    float alpha = 1.0;\n"
        + "    if (uHasTexture > 0.5) {\n"
        + "        vec4 texel = texture2D(uTexture, vTexCoord);\n"
        + "        if (uAlphaCutoff > 0.0 && texel.a < uAlphaCutoff) {\n"
        + "            discard;\n"
        + "        }\n"
        + "        baseColor = applyTone(texel.rgb, uTone);\n"
        + "        alpha = texel.a;\n"
        + "    } else {\n"
        + "        baseColor = uClayColor;\n"
        + "        alpha = 1.0;\n"
        + "    }\n"
        + "    float nLen = length(vNormal);\n"
        + "    vec3 N = nLen > 0.0001 ? (vNormal / nLen) : vec3(0.0, 0.0, 1.0);\n"
        + "    if (uTwoSided > 0.5 && !gl_FrontFacing) {\n"
        + "        N = -N;\n"
        + "    }\n"
        + "    vec3 L_key  = normalize(vec3(0.45, 0.55, 0.70));\n"
        + "    vec3 L_fill = normalize(vec3(-0.65, 0.15, 0.74));\n"
        + "    vec3 L_rim  = normalize(vec3(0.00, 0.45, -0.89));\n"
        + "    float ndlKey  = max(dot(N, L_key), 0.0);\n"
        + "    float ndlFill = max(dot(N, L_fill), 0.0);\n"
        + "    float ndlRim  = max(dot(N, L_rim), 0.0);\n"
        + "    vec3 lit = vec3(0.38)\n"
        + "        + vec3(1.00, 0.98, 0.95) * (ndlKey * 0.52)\n"
        + "        + vec3(0.88, 0.93, 1.00) * (ndlFill * 0.22)\n"
        + "        + vec3(1.00, 0.92, 0.78) * (ndlRim * ndlRim * 0.16);\n"
        + "    vec3 spec = vec3(0.0);\n"
        + "    if (uHasTexture < 0.5) {\n"
        + "        vec3 H = normalize(L_key + vec3(0.0, 0.0, 1.0));\n"
        + "        float ndh = max(dot(N, H), 0.0);\n"
        + "        if (ndh > 0.0001) {\n"
        + "            spec = vec3(0.95, 0.92, 0.88) * (pow(ndh, 24.0) * 0.10);\n"
        + "        }\n"
        + "    }\n"
        + "    gl_FragColor = vec4(clamp(baseColor * lit + spec, 0.0, 1.0), alpha);\n"
        + "}\n";

    public interface OnGlErrorListener {
        void onGlError(String reason);
    }

    public interface OnCameraInteractionListener {
        void onUserOrbitChanged();
        void onCameraReset();
    }

    /**
     * Immutable parsed representation of an F3D1 binary mesh blob.
     * Kept pure Java so host-side isolated checks can validate every invariant.
     */
    public static final class MeshData {
        public final int version;
        public final int vertexCount;
        public final int faceIndexCount;
        public final int hairIndexCount;
        public final int eyelashIndexCount;
        public final int flags;
        public final float[] vertices;
        public final short[] faceIndices;
        public final short[] hairIndices;
        public final short[] eyelashIndices;

        MeshData(
            int version,
            int vertexCount,
            int faceIndexCount,
            int hairIndexCount,
            int eyelashIndexCount,
            int flags,
            float[] vertices,
            short[] faceIndices,
            short[] hairIndices,
            short[] eyelashIndices
        ) {
            this.version = version;
            this.vertexCount = vertexCount;
            this.faceIndexCount = faceIndexCount;
            this.hairIndexCount = hairIndexCount;
            this.eyelashIndexCount = eyelashIndexCount;
            this.flags = flags;
            this.vertices = vertices;
            this.faceIndices = faceIndices;
            this.hairIndices = hairIndices;
            this.eyelashIndices = eyelashIndices;
        }

        public boolean hasHairMesh() {
            return this.hairIndexCount > 0;
        }

        public boolean hasEyelashMesh() {
            return this.eyelashIndexCount > 0;
        }
    }

    // Shared synchronized state between UI thread and GL thread
    private final Object stateLock = new Object();
    private MeshData cachedMesh;
    private FloatBuffer cachedVertexBuf;
    private ShortBuffer cachedFaceIdxBuf;
    private ShortBuffer cachedHairIdxBuf;
    private ShortBuffer cachedEyelashIdxBuf;
    private Bitmap cachedFaceBitmap;
    private Bitmap cachedHairBitmap;
    private boolean meshDirty;
    private boolean faceTexDirty;
    private boolean hairTexDirty;

    // Camera state
    private float yawDeg = DEFAULT_YAW_DEG;
    private float pitchDeg = DEFAULT_PITCH_DEG;
    private float zoom = DEFAULT_ZOOM;

    // Low-Gfx state
    private boolean lowGfxMode = false;
    private boolean lowGfxHideHair = true;
    private boolean lowGfxHideEyelash = true;
    private float lowGfxUvScaleX = 1.0f;
    private float lowGfxUvScaleY = 1.0f;
    private float lowGfxUvOffsetX = 0.0f;
    private float lowGfxUvOffsetY = 0.0f;

    // Live GLSL tone uniforms: [brightness, contrast, warmth, saturation]
    private final float[] faceTone = new float[]{0.0f, 0.0f, 0.0f, 0.0f};
    private final float[] hairTone = new float[]{0.0f, 0.0f, 0.0f, 0.0f};

    // GL-thread-only handles and scratch matrices
    private int programId = 0;
    private int locPos = -1;
    private int locNorm = -1;
    private int locUv = -1;
    private int locMvp = -1;
    private int locNormalMat = -1;
    private int locUvScale = -1;
    private int locUvOffset = -1;
    private int locTex = -1;
    private int locHasTex = -1;
    private int locTwoSided = -1;
    private int locAlphaCutoff = -1;
    private int locClayColor = -1;
    private int locTone = -1;

    private int vboId = 0;
    private int faceIboId = 0;
    private int hairIboId = 0;
    private int eyelashIboId = 0;
    private int uploadedFaceCount = 0;
    private int uploadedHairCount = 0;
    private int uploadedEyelashCount = 0;
    private int faceTexId = 0;
    private int hairTexId = 0;
    private boolean hasUploadedFaceTex = false;
    private boolean hasUploadedHairTex = false;

    private int surfaceWidth = 1;
    private int surfaceHeight = 1;
    private final float[] projMatrix = new float[16];
    private final float[] viewMatrix = new float[16];
    private final float[] modelMatrix = new float[16];
    private final float[] mvMatrix = new float[16];
    private final float[] mvpMatrix = new float[16];
    private final float[] normalMatrix3 = new float[9];

    private volatile boolean glReady = false;
    private volatile boolean glFailed = false;
    private volatile boolean released = false;
    private boolean rendererBound = false;
    private boolean pausedState = false;

    private OnGlErrorListener glErrorListener;
    private OnCameraInteractionListener cameraListener;

    // Touch gesture tracking (UI thread only)
    private final GestureDetector doubleTapDetector;
    private int activePointerId = MotionEvent.INVALID_POINTER_ID;
    private float lastTouchX = 0.0f;
    private float lastTouchY = 0.0f;
    private boolean isPinching = false;
    private float prevPinchSpan = 0.0f;

    public Face3DPreviewView(Context context) {
        super(context);
        this.doubleTapDetector = new GestureDetector(context, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onDown(MotionEvent e) {
                return true;
            }

            @Override
            public boolean onDoubleTap(MotionEvent e) {
                applyCameraPreset(PRESET_RESET);
                OnCameraInteractionListener cb = Face3DPreviewView.this.cameraListener;
                if (cb != null) {
                    cb.onCameraReset();
                }
                return true;
            }
        });

        setEGLContextClientVersion(2);
        // 8-8-8-8 RGBA + 16-bit depth, no stencil needed
        setEGLConfigChooser(8, 8, 8, 8, 16, 0);
        setZOrderMediaOverlay(true);
        setPreserveEGLContextOnPause(true);
        setRenderer(this);
        this.rendererBound = true;
        setRenderMode(RENDERMODE_WHEN_DIRTY);
    }

    public static boolean isOpenGlEs2Supported(Context context) {
        if (context == null) {
            return false;
        }
        try {
            ActivityManager am = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
            if (am == null) {
                return true;
            }
            ConfigurationInfo info = am.getDeviceConfigurationInfo();
            if (info == null) {
                return true;
            }
            return info.reqGlEsVersion == 0 || info.reqGlEsVersion >= 0x20000;
        } catch (Throwable ignored) {
            return true;
        }
    }

    public void setOnGlErrorListener(OnGlErrorListener listener) {
        this.glErrorListener = listener;
    }

    public void setOnCameraInteractionListener(OnCameraInteractionListener listener) {
        this.cameraListener = listener;
    }

    public boolean isGlFailed() {
        return this.glFailed;
    }

    // =========================================================================
    // Public Model, Texture, Tone, Camera & Lifecycle Controls (UI Thread)
    // =========================================================================

    /**
     * Loads a parsed F3D1 mesh and owned face/hair Bitmaps into the 3D viewer.
     * Face3DPreviewView takes exclusive ownership of faceBitmapOwned and
     * hairBitmapOwned and recycles them when replaced or released.
     */
    public void setModelData(
        MeshData mesh,
        Bitmap faceBitmapOwned,
        Bitmap hairBitmapOwned,
        boolean hideHairInLowGfx,
        boolean hideEyelashInLowGfx,
        float lowGfxScaleX,
        float lowGfxScaleY,
        float lowGfxOffsetX,
        float lowGfxOffsetY
    ) {
        FloatBuffer vb = mesh != null ? toDirectFloatBuffer(mesh.vertices) : null;
        ShortBuffer fb = (mesh != null && mesh.faceIndexCount > 0) ? toDirectShortBuffer(mesh.faceIndices) : null;
        ShortBuffer hb = (mesh != null && mesh.hairIndexCount > 0) ? toDirectShortBuffer(mesh.hairIndices) : null;
        ShortBuffer eb = (mesh != null && mesh.eyelashIndexCount > 0) ? toDirectShortBuffer(mesh.eyelashIndices) : null;

        synchronized (this.stateLock) {
            if (this.released) {
                recycleQuiet(faceBitmapOwned);
                recycleQuiet(hairBitmapOwned);
                return;
            }
            Bitmap oldFace = this.cachedFaceBitmap;
            Bitmap oldHair = this.cachedHairBitmap;

            this.cachedMesh = mesh;
            this.cachedVertexBuf = vb;
            this.cachedFaceIdxBuf = fb;
            this.cachedHairIdxBuf = hb;
            this.cachedEyelashIdxBuf = eb;
            this.cachedFaceBitmap = faceBitmapOwned;
            this.cachedHairBitmap = hairBitmapOwned;

            this.lowGfxHideHair = hideHairInLowGfx;
            this.lowGfxHideEyelash = hideEyelashInLowGfx;
            this.lowGfxUvScaleX = isFinitePositive(lowGfxScaleX) ? lowGfxScaleX : 1.0f;
            this.lowGfxUvScaleY = isFinitePositive(lowGfxScaleY) ? lowGfxScaleY : 1.0f;
            this.lowGfxUvOffsetX = Float.isNaN(lowGfxOffsetX) || Float.isInfinite(lowGfxOffsetX) ? 0.0f : lowGfxOffsetX;
            this.lowGfxUvOffsetY = Float.isNaN(lowGfxOffsetY) || Float.isInfinite(lowGfxOffsetY) ? 0.0f : lowGfxOffsetY;

            this.meshDirty = true;
            this.faceTexDirty = true;
            this.hairTexDirty = true;

            if (oldFace != null && oldFace != faceBitmapOwned) {
                recycleQuiet(oldFace);
            }
            if (oldHair != null && oldHair != hairBitmapOwned) {
                recycleQuiet(oldHair);
            }
        }
        requestRenderSafe();
    }

    /**
     * Replaces a single owned diffuse texture (target = "face" or "hair") in-place.
     */
    public void updateTexture(String target, Bitmap bitmapOwned) {
        boolean isHair = "hair".equals(target);
        synchronized (this.stateLock) {
            if (this.released) {
                recycleQuiet(bitmapOwned);
                return;
            }
            if (isHair) {
                Bitmap old = this.cachedHairBitmap;
                this.cachedHairBitmap = bitmapOwned;
                this.hairTexDirty = true;
                if (old != null && old != bitmapOwned) {
                    recycleQuiet(old);
                }
            } else {
                Bitmap old = this.cachedFaceBitmap;
                this.cachedFaceBitmap = bitmapOwned;
                this.faceTexDirty = true;
                if (old != null && old != bitmapOwned) {
                    recycleQuiet(old);
                }
            }
        }
        requestRenderSafe();
    }

    public void setLowGfxMode(boolean enabled) {
        synchronized (this.stateLock) {
            if (this.lowGfxMode == enabled) {
                return;
            }
            this.lowGfxMode = enabled;
        }
        requestRenderSafe();
    }

    public boolean isLowGfxMode() {
        synchronized (this.stateLock) {
            return this.lowGfxMode;
        }
    }

    public void setTone(String target, float brightness, float contrast, float warmth, float saturation) {
        float b = clampFloat(brightness, -1.0f, 1.0f);
        float c = clampFloat(contrast, -1.0f, 1.0f);
        float w = clampFloat(warmth, -1.0f, 1.0f);
        float s = clampFloat(saturation, -1.0f, 1.0f);
        boolean isHair = "hair".equals(target);
        synchronized (this.stateLock) {
            float[] dst = isHair ? this.hairTone : this.faceTone;
            dst[0] = b;
            dst[1] = c;
            dst[2] = w;
            dst[3] = s;
        }
        requestRenderSafe();
    }

    public void resetTone(String target) {
        setTone(target, 0.0f, 0.0f, 0.0f, 0.0f);
    }

    public void resetAllTones() {
        synchronized (this.stateLock) {
            for (int i = 0; i < 4; i++) {
                this.faceTone[i] = 0.0f;
                this.hairTone[i] = 0.0f;
            }
        }
        requestRenderSafe();
    }

    public void applyCameraPreset(int preset) {
        synchronized (this.stateLock) {
            if (preset == PRESET_THREE_QUARTER) {
                this.yawDeg = 28.0f;
                this.pitchDeg = 5.0f;
                this.zoom = 1.0f;
            } else if (preset == PRESET_SIDE) {
                this.yawDeg = 70.0f;
                this.pitchDeg = 4.0f;
                this.zoom = 1.0f;
            } else {
                // PRESET_FRONT or PRESET_RESET
                this.yawDeg = DEFAULT_YAW_DEG;
                this.pitchDeg = DEFAULT_PITCH_DEG;
                this.zoom = DEFAULT_ZOOM;
            }
        }
        requestRenderSafe();
    }

    public void safePause() {
        if (!this.rendererBound || this.pausedState) {
            return;
        }
        this.pausedState = true;
        try {
            super.onPause();
        } catch (Throwable ignored) {
        }
    }

    public void safeResume() {
        if (!this.rendererBound || this.released) {
            return;
        }
        if (this.pausedState) {
            this.pausedState = false;
            try {
                super.onResume();
            } catch (Throwable ignored) {
            }
        }
        requestRenderSafe();
    }

    public void release() {
        if (this.released) {
            return;
        }
        this.released = true;
        if (this.rendererBound) {
            try {
                queueEvent(new Runnable() {
                    @Override
                    public void run() {
                        deleteGlResourcesOnGlThread();
                    }
                });
            } catch (Throwable ignored) {
            }
        }
        safePause();
        synchronized (this.stateLock) {
            recycleQuiet(this.cachedFaceBitmap);
            recycleQuiet(this.cachedHairBitmap);
            this.cachedFaceBitmap = null;
            this.cachedHairBitmap = null;
            this.cachedMesh = null;
            this.cachedVertexBuf = null;
            this.cachedFaceIdxBuf = null;
            this.cachedHairIdxBuf = null;
            this.cachedEyelashIdxBuf = null;
        }
    }

    private void requestRenderSafe() {
        if (this.rendererBound && !this.released && !this.glFailed) {
            try {
                requestRender();
            } catch (Throwable ignored) {
            }
        }
    }

    @Override
    protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (this.released) {
            return;
        }
        if (visibility == View.VISIBLE && getVisibility() == View.VISIBLE) {
            safeResume();
        } else {
            safePause();
        }
    }

    // =========================================================================
    // Touch Controls: 1-Finger Orbit, 2-Finger Pinch Zoom, Double-Tap Reset
    // =========================================================================

    @Override
    public boolean performClick() {
        return super.performClick();
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event == null || this.released || this.glFailed) {
            return false;
        }
        this.doubleTapDetector.onTouchEvent(event);

        int action = event.getActionMasked();
        switch (action) {
            case MotionEvent.ACTION_DOWN: {
                setParentInterceptDisallowed(true);
                this.activePointerId = event.getPointerId(0);
                this.lastTouchX = event.getX(0);
                this.lastTouchY = event.getY(0);
                this.isPinching = false;
                break;
            }
            case MotionEvent.ACTION_POINTER_DOWN: {
                setParentInterceptDisallowed(true);
                if (event.getPointerCount() >= 2) {
                    this.isPinching = true;
                    this.prevPinchSpan = computePinchSpan(event);
                }
                break;
            }
            case MotionEvent.ACTION_MOVE: {
                if (event.getPointerCount() >= 2) {
                    float curSpan = computePinchSpan(event);
                    if (!this.isPinching) {
                        this.isPinching = true;
                        this.prevPinchSpan = curSpan;
                    } else if (this.prevPinchSpan > 8.0f && curSpan > 8.0f) {
                        float scale = curSpan / this.prevPinchSpan;
                        if (scale > 0.5f && scale < 2.0f) {
                            synchronized (this.stateLock) {
                                this.zoom = clampZoom(this.zoom * scale);
                            }
                            this.prevPinchSpan = curSpan;
                            notifyUserOrbitChanged();
                            requestRenderSafe();
                        }
                    }
                } else if (!this.isPinching && this.activePointerId != MotionEvent.INVALID_POINTER_ID) {
                    int idx = event.findPointerIndex(this.activePointerId);
                    if (idx >= 0) {
                        float x = event.getX(idx);
                        float y = event.getY(idx);
                        float dx = x - this.lastTouchX;
                        float dy = y - this.lastTouchY;
                        this.lastTouchX = x;
                        this.lastTouchY = y;
                        if (Math.abs(dx) > 0.25f || Math.abs(dy) > 0.25f) {
                            float w = Math.max(120.0f, (float) getWidth());
                            float h = Math.max(120.0f, (float) getHeight());
                            synchronized (this.stateLock) {
                                this.yawDeg = wrapYaw(this.yawDeg + (dx / w) * 240.0f);
                                this.pitchDeg = clampPitch(this.pitchDeg + (dy / h) * 120.0f);
                            }
                            notifyUserOrbitChanged();
                            requestRenderSafe();
                        }
                    }
                }
                break;
            }
            case MotionEvent.ACTION_POINTER_UP: {
                int liftedIdx = event.getActionIndex();
                int liftedId = event.getPointerId(liftedIdx);
                if (event.getPointerCount() <= 2) {
                    this.isPinching = false;
                    int newIdx = (liftedIdx == 0) ? 1 : 0;
                    if (newIdx < event.getPointerCount()) {
                        this.activePointerId = event.getPointerId(newIdx);
                        this.lastTouchX = event.getX(newIdx);
                        this.lastTouchY = event.getY(newIdx);
                    } else {
                        this.activePointerId = MotionEvent.INVALID_POINTER_ID;
                    }
                } else if (liftedId == this.activePointerId) {
                    int newIdx = (liftedIdx == 0) ? 1 : 0;
                    this.activePointerId = event.getPointerId(newIdx);
                    this.lastTouchX = event.getX(newIdx);
                    this.lastTouchY = event.getY(newIdx);
                }
                break;
            }
            case MotionEvent.ACTION_UP:
                performClick();
                // fall through
            case MotionEvent.ACTION_CANCEL: {
                this.activePointerId = MotionEvent.INVALID_POINTER_ID;
                this.isPinching = false;
                setParentInterceptDisallowed(false);
                break;
            }
            default:
                break;
        }
        return true;
    }

    private void setParentInterceptDisallowed(boolean disallow) {
        ViewParent p = getParent();
        if (p != null) {
            p.requestDisallowInterceptTouchEvent(disallow);
        }
    }

    private void notifyUserOrbitChanged() {
        OnCameraInteractionListener cb = this.cameraListener;
        if (cb != null) {
            cb.onUserOrbitChanged();
        }
    }

    private static float computePinchSpan(MotionEvent e) {
        float dx = e.getX(0) - e.getX(1);
        float dy = e.getY(0) - e.getY(1);
        return (float) Math.sqrt(dx * dx + dy * dy);
    }

    // =========================================================================
    // GLSurfaceView.Renderer Implementation (GL Thread)
    // =========================================================================

    @Override
    public void onSurfaceCreated(GL10 gl, EGLConfig config) {
        // Fresh EGL context: discard stale handle IDs and mark cached assets dirty for upload
        this.programId = 0;
        this.vboId = 0;
        this.faceIboId = 0;
        this.hairIboId = 0;
        this.eyelashIboId = 0;
        this.uploadedFaceCount = 0;
        this.uploadedHairCount = 0;
        this.uploadedEyelashCount = 0;
        this.faceTexId = 0;
        this.hairTexId = 0;
        this.hasUploadedFaceTex = false;
        this.hasUploadedHairTex = false;
        this.glReady = false;

        try {
            GLES20.glClearColor(CLEAR_R, CLEAR_G, CLEAR_B, 1.0f);
            GLES20.glEnable(GLES20.GL_DEPTH_TEST);
            GLES20.glDepthFunc(GLES20.GL_LEQUAL);
            GLES20.glFrontFace(GLES20.GL_CCW);

            this.programId = buildProgram(VERTEX_SHADER_SRC, FRAGMENT_SHADER_SRC);
            this.locPos = GLES20.glGetAttribLocation(this.programId, "aPosition");
            this.locNorm = GLES20.glGetAttribLocation(this.programId, "aNormal");
            this.locUv = GLES20.glGetAttribLocation(this.programId, "aTexCoord");

            this.locMvp = GLES20.glGetUniformLocation(this.programId, "uMvpMatrix");
            this.locNormalMat = GLES20.glGetUniformLocation(this.programId, "uNormalMatrix");
            this.locUvScale = GLES20.glGetUniformLocation(this.programId, "uUvScale");
            this.locUvOffset = GLES20.glGetUniformLocation(this.programId, "uUvOffset");
            this.locTex = GLES20.glGetUniformLocation(this.programId, "uTexture");
            this.locHasTex = GLES20.glGetUniformLocation(this.programId, "uHasTexture");
            this.locTwoSided = GLES20.glGetUniformLocation(this.programId, "uTwoSided");
            this.locAlphaCutoff = GLES20.glGetUniformLocation(this.programId, "uAlphaCutoff");
            this.locClayColor = GLES20.glGetUniformLocation(this.programId, "uClayColor");
            this.locTone = GLES20.glGetUniformLocation(this.programId, "uTone");

            if (this.locPos < 0 || this.locNorm < 0 || this.locUv < 0 || this.locMvp < 0) {
                throw new IllegalStateException("Shader missing required attribute/uniform locations.");
            }

            synchronized (this.stateLock) {
                this.meshDirty = (this.cachedMesh != null);
                this.faceTexDirty = (this.cachedFaceBitmap != null);
                this.hairTexDirty = (this.cachedHairBitmap != null);
            }
            this.glReady = true;
            this.glFailed = false;
        } catch (final Throwable t) {
            this.glReady = false;
            this.glFailed = true;
            final String msg = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
            post(new Runnable() {
                @Override
                public void run() {
                    OnGlErrorListener cb = Face3DPreviewView.this.glErrorListener;
                    if (cb != null) {
                        cb.onGlError(msg);
                    }
                }
            });
        }
    }

    @Override
    public void onSurfaceChanged(GL10 gl, int width, int height) {
        this.surfaceWidth = Math.max(1, width);
        this.surfaceHeight = Math.max(1, height);
        GLES20.glViewport(0, 0, this.surfaceWidth, this.surfaceHeight);
        float aspect = (float) this.surfaceWidth / (float) this.surfaceHeight;
        buildPerspectiveMatrix(this.projMatrix, CAMERA_FOV_Y_DEG, aspect, CAMERA_NEAR_Z, CAMERA_FAR_Z);
        requestRenderSafe();
    }

    @Override
    public void onDrawFrame(GL10 gl) {
        GLES20.glClearColor(CLEAR_R, CLEAR_G, CLEAR_B, 1.0f);
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT | GLES20.GL_DEPTH_BUFFER_BIT);

        if (!this.glReady || this.released || this.glFailed || this.programId == 0) {
            return;
        }

        // Snapshot mutable state & upload any newly provided mesh/textures under lock
        float curYaw;
        float curPitch;
        float curZoom;
        boolean curLowGfx;
        boolean curHideHair;
        boolean curHideEyelash;
        float curLowScaleX;
        float curLowScaleY;
        float curLowOffX;
        float curLowOffY;
        float fTone0, fTone1, fTone2, fTone3;
        float hTone0, hTone1, hTone2, hTone3;

        synchronized (this.stateLock) {
            if (this.released) {
                return;
            }
            if (this.meshDirty) {
                uploadMeshBuffersLocked();
                this.meshDirty = false;
            }
            if (this.faceTexDirty) {
                this.faceTexId = uploadTextureLocked(this.faceTexId, this.cachedFaceBitmap);
                this.hasUploadedFaceTex = (this.faceTexId != 0);
                this.faceTexDirty = false;
            }
            if (this.hairTexDirty) {
                this.hairTexId = uploadTextureLocked(this.hairTexId, this.cachedHairBitmap);
                this.hasUploadedHairTex = (this.hairTexId != 0);
                this.hairTexDirty = false;
            }

            curYaw = this.yawDeg;
            curPitch = this.pitchDeg;
            curZoom = this.zoom;
            curLowGfx = this.lowGfxMode;
            curHideHair = this.lowGfxHideHair;
            curHideEyelash = this.lowGfxHideEyelash;
            curLowScaleX = this.lowGfxUvScaleX;
            curLowScaleY = this.lowGfxUvScaleY;
            curLowOffX = this.lowGfxUvOffsetX;
            curLowOffY = this.lowGfxUvOffsetY;
            fTone0 = this.faceTone[0];
            fTone1 = this.faceTone[1];
            fTone2 = this.faceTone[2];
            fTone3 = this.faceTone[3];
            hTone0 = this.hairTone[0];
            hTone1 = this.hairTone[1];
            hTone2 = this.hairTone[2];
            hTone3 = this.hairTone[3];
        }

        if (this.vboId == 0 || (this.uploadedFaceCount <= 0 && this.uploadedHairCount <= 0 && this.uploadedEyelashCount <= 0)) {
            return;
        }

        // Compute MVP and 3x3 view-space normal matrix
        float eyeZ = CAMERA_EYE_Z_BASE / clampZoom(curZoom);
        buildLookAtMatrix(
            this.viewMatrix,
            0.0f, CAMERA_EYE_Y, eyeZ,
            0.0f, CAMERA_TARGET_Y, 0.0f,
            0.0f, 1.0f, 0.0f
        );
        buildModelMatrix(this.modelMatrix, curYaw, curPitch);
        multiplyMat4(this.mvMatrix, this.viewMatrix, this.modelMatrix);
        multiplyMat4(this.mvpMatrix, this.projMatrix, this.mvMatrix);
        extractUpperLeftMat3(this.normalMatrix3, this.mvMatrix);

        GLES20.glUseProgram(this.programId);
        GLES20.glUniformMatrix4fv(this.locMvp, 1, false, this.mvpMatrix, 0);
        GLES20.glUniformMatrix3fv(this.locNormalMat, 1, false, this.normalMatrix3, 0);
        GLES20.glUniform1i(this.locTex, 0);

        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, this.vboId);
        GLES20.glEnableVertexAttribArray(this.locPos);
        GLES20.glVertexAttribPointer(this.locPos, 3, GLES20.GL_FLOAT, false, F3D1_VERTEX_STRIDE_BYTES, 0);
        GLES20.glEnableVertexAttribArray(this.locNorm);
        GLES20.glVertexAttribPointer(this.locNorm, 3, GLES20.GL_FLOAT, false, F3D1_VERTEX_STRIDE_BYTES, 12);
        GLES20.glEnableVertexAttribArray(this.locUv);
        GLES20.glVertexAttribPointer(this.locUv, 2, GLES20.GL_FLOAT, false, F3D1_VERTEX_STRIDE_BYTES, 24);

        GLES20.glActiveTexture(GLES20.GL_TEXTURE0);

        // Pass 1: Face submesh (opaque, CCW backface culled)
        if (this.faceIboId != 0 && this.uploadedFaceCount > 0) {
            GLES20.glEnable(GLES20.GL_DEPTH_TEST);
            GLES20.glDepthMask(true);
            GLES20.glDepthFunc(GLES20.GL_LEQUAL);
            GLES20.glDisable(GLES20.GL_BLEND);
            GLES20.glEnable(GLES20.GL_CULL_FACE);
            GLES20.glFrontFace(GLES20.GL_CCW);
            GLES20.glCullFace(GLES20.GL_BACK);

            if (curLowGfx) {
                GLES20.glUniform2f(this.locUvScale, curLowScaleX, curLowScaleY);
                GLES20.glUniform2f(this.locUvOffset, curLowOffX, curLowOffY);
            } else {
                GLES20.glUniform2f(this.locUvScale, 1.0f, 1.0f);
                GLES20.glUniform2f(this.locUvOffset, 0.0f, 0.0f);
            }
            GLES20.glUniform1f(this.locTwoSided, 0.0f);
            GLES20.glUniform1f(this.locAlphaCutoff, 0.0f);
            GLES20.glUniform3f(this.locClayColor, CLAY_FACE_R, CLAY_FACE_G, CLAY_FACE_B);
            GLES20.glUniform4f(this.locTone, fTone0, fTone1, fTone2, fTone3);

            if (this.hasUploadedFaceTex && this.faceTexId != 0) {
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, this.faceTexId);
                GLES20.glUniform1f(this.locHasTex, 1.0f);
            } else {
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0);
                GLES20.glUniform1f(this.locHasTex, 0.0f);
            }

            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, this.faceIboId);
            GLES20.glDrawElements(GLES20.GL_TRIANGLES, this.uploadedFaceCount, GLES20.GL_UNSIGNED_SHORT, 0);
        }

        // Pass 2: Hair submesh (two-sided, alpha cutout core + blended fringe)
        boolean drawHair = this.hairIboId != 0 && this.uploadedHairCount > 0 && (!curLowGfx || !curHideHair);
        if (drawHair) {
            GLES20.glDisable(GLES20.GL_CULL_FACE);
            GLES20.glUniform2f(this.locUvScale, 1.0f, 1.0f);
            GLES20.glUniform2f(this.locUvOffset, 0.0f, 0.0f);
            GLES20.glUniform1f(this.locTwoSided, 1.0f);
            GLES20.glUniform3f(this.locClayColor, CLAY_HAIR_R, CLAY_HAIR_G, CLAY_HAIR_B);
            GLES20.glUniform4f(this.locTone, hTone0, hTone1, hTone2, hTone3);
            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, this.hairIboId);

            if (this.hasUploadedHairTex && this.hairTexId != 0) {
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, this.hairTexId);
                GLES20.glUniform1f(this.locHasTex, 1.0f);

                // Pass 2a: Solid hair core writes depth cleanly so back strands never bleed through
                GLES20.glDepthMask(true);
                GLES20.glDepthFunc(GLES20.GL_LEQUAL);
                GLES20.glDisable(GLES20.GL_BLEND);
                GLES20.glUniform1f(this.locAlphaCutoff, 0.55f);
                GLES20.glDrawElements(GLES20.GL_TRIANGLES, this.uploadedHairCount, GLES20.GL_UNSIGNED_SHORT, 0);

                // Pass 2b: Soft translucent hair fringe (0.25 <= alpha < 0.55) blended in front of core
                GLES20.glDepthMask(false);
                GLES20.glDepthFunc(GLES20.GL_LESS);
                GLES20.glEnable(GLES20.GL_BLEND);
                GLES20.glBlendFunc(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA);
                GLES20.glUniform1f(this.locAlphaCutoff, 0.25f);
                GLES20.glDrawElements(GLES20.GL_TRIANGLES, this.uploadedHairCount, GLES20.GL_UNSIGNED_SHORT, 0);

                GLES20.glDepthMask(true);
                GLES20.glDepthFunc(GLES20.GL_LEQUAL);
                GLES20.glDisable(GLES20.GL_BLEND);
            } else {
                // Clay-shaded hair sculpture (e.g. official Konami LOD1 without local diffuse pack)
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0);
                GLES20.glUniform1f(this.locHasTex, 0.0f);
                GLES20.glUniform1f(this.locAlphaCutoff, 0.0f);
                GLES20.glDepthMask(true);
                GLES20.glDepthFunc(GLES20.GL_LEQUAL);
                GLES20.glDisable(GLES20.GL_BLEND);
                GLES20.glDrawElements(GLES20.GL_TRIANGLES, this.uploadedHairCount, GLES20.GL_UNSIGNED_SHORT, 0);
            }
        }

        // Pass 3: Optional Eyelash submesh
        boolean drawLash = this.eyelashIboId != 0 && this.uploadedEyelashCount > 0 && (!curLowGfx || !curHideEyelash);
        if (drawLash) {
            GLES20.glDisable(GLES20.GL_CULL_FACE);
            GLES20.glDepthMask(false);
            GLES20.glDepthFunc(GLES20.GL_LEQUAL);
            GLES20.glEnable(GLES20.GL_BLEND);
            GLES20.glBlendFunc(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA);
            GLES20.glUniform2f(this.locUvScale, 1.0f, 1.0f);
            GLES20.glUniform2f(this.locUvOffset, 0.0f, 0.0f);
            GLES20.glUniform1f(this.locTwoSided, 1.0f);
            GLES20.glUniform3f(this.locClayColor, CLAY_LASH_R, CLAY_LASH_G, CLAY_LASH_B);
            GLES20.glUniform4f(this.locTone, fTone0, fTone1, fTone2, fTone3);

            if (this.hasUploadedFaceTex && this.faceTexId != 0) {
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, this.faceTexId);
                GLES20.glUniform1f(this.locHasTex, 1.0f);
                GLES20.glUniform1f(this.locAlphaCutoff, 0.25f);
            } else {
                GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0);
                GLES20.glUniform1f(this.locHasTex, 0.0f);
                GLES20.glUniform1f(this.locAlphaCutoff, 0.0f);
            }

            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, this.eyelashIboId);
            GLES20.glDrawElements(GLES20.GL_TRIANGLES, this.uploadedEyelashCount, GLES20.GL_UNSIGNED_SHORT, 0);

            GLES20.glDepthMask(true);
            GLES20.glDisable(GLES20.GL_BLEND);
        }

        // Unbind buffers cleanly
        GLES20.glDisableVertexAttribArray(this.locPos);
        GLES20.glDisableVertexAttribArray(this.locNorm);
        GLES20.glDisableVertexAttribArray(this.locUv);
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0);
        GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, 0);
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0);
    }

    private void uploadMeshBuffersLocked() {
        deleteBufferIfValid(this.vboId);
        deleteBufferIfValid(this.faceIboId);
        deleteBufferIfValid(this.hairIboId);
        deleteBufferIfValid(this.eyelashIboId);
        this.vboId = 0;
        this.faceIboId = 0;
        this.hairIboId = 0;
        this.eyelashIboId = 0;
        this.uploadedFaceCount = 0;
        this.uploadedHairCount = 0;
        this.uploadedEyelashCount = 0;

        if (this.cachedMesh == null || this.cachedVertexBuf == null) {
            return;
        }

        int[] ids = new int[1];
        GLES20.glGenBuffers(1, ids, 0);
        this.vboId = ids[0];
        if (this.vboId != 0) {
            this.cachedVertexBuf.position(0);
            GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, this.vboId);
            GLES20.glBufferData(
                GLES20.GL_ARRAY_BUFFER,
                this.cachedVertexBuf.capacity() * 4,
                this.cachedVertexBuf,
                GLES20.GL_STATIC_DRAW
            );
            GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0);
        }

        if (this.cachedFaceIdxBuf != null && this.cachedMesh.faceIndexCount > 0) {
            this.faceIboId = uploadIndexBuffer(this.cachedFaceIdxBuf);
            this.uploadedFaceCount = this.faceIboId != 0 ? this.cachedMesh.faceIndexCount : 0;
        }
        if (this.cachedHairIdxBuf != null && this.cachedMesh.hairIndexCount > 0) {
            this.hairIboId = uploadIndexBuffer(this.cachedHairIdxBuf);
            this.uploadedHairCount = this.hairIboId != 0 ? this.cachedMesh.hairIndexCount : 0;
        }
        if (this.cachedEyelashIdxBuf != null && this.cachedMesh.eyelashIndexCount > 0) {
            this.eyelashIboId = uploadIndexBuffer(this.cachedEyelashIdxBuf);
            this.uploadedEyelashCount = this.eyelashIboId != 0 ? this.cachedMesh.eyelashIndexCount : 0;
        }
    }

    private static int uploadIndexBuffer(ShortBuffer sb) {
        int[] ids = new int[1];
        GLES20.glGenBuffers(1, ids, 0);
        int id = ids[0];
        if (id != 0) {
            sb.position(0);
            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, id);
            GLES20.glBufferData(
                GLES20.GL_ELEMENT_ARRAY_BUFFER,
                sb.capacity() * 2,
                sb,
                GLES20.GL_STATIC_DRAW
            );
            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, 0);
        }
        return id;
    }

    private static int uploadTextureLocked(int existingTexId, Bitmap bitmap) {
        if (existingTexId != 0) {
            int[] old = new int[]{existingTexId};
            GLES20.glDeleteTextures(1, old, 0);
        }
        if (bitmap == null || bitmap.isRecycled()) {
            return 0;
        }
        int[] ids = new int[1];
        GLES20.glGenTextures(1, ids, 0);
        int texId = ids[0];
        if (texId == 0) {
            return 0;
        }
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texId);
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR);
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR);
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE);
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE);
        // GLUtils.texImage2D uploads PNG row 0 at v=0 (top), matching UE4 UV0 V-axis without flip.
        GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0);
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0);
        return texId;
    }

    private void deleteGlResourcesOnGlThread() {
        deleteBufferIfValid(this.vboId);
        deleteBufferIfValid(this.faceIboId);
        deleteBufferIfValid(this.hairIboId);
        deleteBufferIfValid(this.eyelashIboId);
        this.vboId = 0;
        this.faceIboId = 0;
        this.hairIboId = 0;
        this.eyelashIboId = 0;
        if (this.faceTexId != 0) {
            GLES20.glDeleteTextures(1, new int[]{this.faceTexId}, 0);
            this.faceTexId = 0;
        }
        if (this.hairTexId != 0) {
            GLES20.glDeleteTextures(1, new int[]{this.hairTexId}, 0);
            this.hairTexId = 0;
        }
        if (this.programId != 0) {
            GLES20.glDeleteProgram(this.programId);
            this.programId = 0;
        }
        this.glReady = false;
    }

    private static void deleteBufferIfValid(int id) {
        if (id != 0) {
            GLES20.glDeleteBuffers(1, new int[]{id}, 0);
        }
    }

    private static int buildProgram(String vsSrc, String fsSrc) {
        int vs = compileShader(GLES20.GL_VERTEX_SHADER, vsSrc);
        int fs = 0;
        int prog = 0;
        try {
            fs = compileShader(GLES20.GL_FRAGMENT_SHADER, fsSrc);
            prog = GLES20.glCreateProgram();
            if (prog == 0) {
                throw new IllegalStateException("glCreateProgram returned 0");
            }
            GLES20.glAttachShader(prog, vs);
            GLES20.glAttachShader(prog, fs);
            GLES20.glLinkProgram(prog);
            int[] linkStatus = new int[1];
            GLES20.glGetProgramiv(prog, GLES20.GL_LINK_STATUS, linkStatus, 0);
            if (linkStatus[0] == 0) {
                String log = GLES20.glGetProgramInfoLog(prog);
                GLES20.glDeleteProgram(prog);
                prog = 0;
                throw new IllegalStateException("Shader link failed: " + log);
            }
            return prog;
        } finally {
            if (vs != 0) {
                GLES20.glDeleteShader(vs);
            }
            if (fs != 0) {
                GLES20.glDeleteShader(fs);
            }
        }
    }

    private static int compileShader(int type, String src) {
        int shader = GLES20.glCreateShader(type);
        if (shader == 0) {
            throw new IllegalStateException("glCreateShader returned 0");
        }
        GLES20.glShaderSource(shader, src);
        GLES20.glCompileShader(shader);
        int[] compiled = new int[1];
        GLES20.glGetShaderiv(shader, GLES20.GL_COMPILE_STATUS, compiled, 0);
        if (compiled[0] == 0) {
            String log = GLES20.glGetShaderInfoLog(shader);
            GLES20.glDeleteShader(shader);
            throw new IllegalStateException("Shader compile failed (" + type + "): " + log);
        }
        return shader;
    }

    // =========================================================================
    // Pure-Java F3D1 Binary Decoder & Zlib Decompression (Host-Testable!)
    // =========================================================================

    public static byte[] decompressZlib(byte[] compressed) throws IOException {
        if (compressed == null || compressed.length < 2) {
            throw new IOException("Empty or truncated zlib stream.");
        }
        Inflater inflater = new Inflater(false);
        try {
            inflater.setInput(compressed);
            ByteArrayOutputStream out = new ByteArrayOutputStream(Math.min(compressed.length * 2, 512 * 1024));
            byte[] buf = new byte[16384];
            int total = 0;
            while (!inflater.finished()) {
                int n = inflater.inflate(buf);
                if (n > 0) {
                    total += n;
                    if (total > F3D1_MAX_UNCOMPRESSED_BYTES) {
                        throw new IOException("F3D1 uncompressed payload exceeds 8 MB safety limit.");
                    }
                    out.write(buf, 0, n);
                } else {
                    if (inflater.needsDictionary()) {
                        throw new IOException("Unexpected zlib preset dictionary.");
                    }
                    if (inflater.needsInput()) {
                        throw new IOException("Truncated zlib stream before completion.");
                    }
                }
            }
            return out.toByteArray();
        } catch (DataFormatException e) {
            throw new IOException("Invalid zlib stream: " + e.getMessage(), e);
        } finally {
            inflater.end();
        }
    }

    public static MeshData parseF3D1Zlib(byte[] compressed) throws IOException {
        return parseF3D1(decompressZlib(compressed));
    }

    public static MeshData parseF3D1(byte[] raw) throws IOException {
        if (raw == null || raw.length < F3D1_HEADER_BYTES) {
            throw new IOException("F3D1 payload shorter than 32-byte header.");
        }
        if ((raw[0] & 0xFF) != F3D1_MAGIC_0
            || (raw[1] & 0xFF) != F3D1_MAGIC_1
            || (raw[2] & 0xFF) != F3D1_MAGIC_2
            || (raw[3] & 0xFF) != F3D1_MAGIC_3) {
            throw new IOException("Invalid F3D1 magic header.");
        }

        ByteBuffer bb = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN);
        bb.position(4);
        int version = bb.getInt();
        int vcount = bb.getInt();
        int faceIcount = bb.getInt();
        int hairIcount = bb.getInt();
        int eyelashIcount = bb.getInt();
        int flags = bb.getInt();
        int reserved = bb.getInt();

        if (version != F3D1_VERSION) {
            throw new IOException("Unsupported F3D1 version: " + version);
        }
        if (reserved != 0) {
            throw new IOException("Unexpected non-zero F3D1 reserved field: " + reserved);
        }
        if (vcount <= 0 || vcount > F3D1_MAX_VERTICES) {
            throw new IOException("Invalid F3D1 vertex count: " + vcount);
        }
        if (faceIcount < 0 || hairIcount < 0 || eyelashIcount < 0) {
            throw new IOException("Negative F3D1 index count.");
        }
        if ((faceIcount % 3) != 0 || (hairIcount % 3) != 0 || (eyelashIcount % 3) != 0) {
            throw new IOException("F3D1 index count is not a multiple of 3.");
        }
        long totalIndicesLong = (long) faceIcount + (long) hairIcount + (long) eyelashIcount;
        if (totalIndicesLong <= 0L) {
            throw new IOException("F3D1 mesh contains zero triangles.");
        }
        long expectedBytes = (long) F3D1_HEADER_BYTES
            + (long) vcount * (long) F3D1_VERTEX_STRIDE_BYTES
            + totalIndicesLong * 2L;
        if (expectedBytes != (long) raw.length) {
            throw new IOException("F3D1 byte length mismatch: expected " + expectedBytes + ", got " + raw.length);
        }

        float[] vertices = new float[vcount * F3D1_VERTEX_FLOATS];
        for (int i = 0; i < vcount; i++) {
            int base = i * F3D1_VERTEX_FLOATS;
            float px = bb.getFloat();
            float py = bb.getFloat();
            float pz = bb.getFloat();
            float nx = bb.getFloat();
            float ny = bb.getFloat();
            float nz = bb.getFloat();
            float u = bb.getFloat();
            float v = bb.getFloat();

            if (!isFiniteInRange(px, -100.0f, 100.0f)
                || !isFiniteInRange(py, -100.0f, 100.0f)
                || !isFiniteInRange(pz, -100.0f, 100.0f)
                || !isFinite(nx) || !isFinite(ny) || !isFinite(nz)
                || !isFiniteInRange(u, -16.0f, 16.0f)
                || !isFiniteInRange(v, -16.0f, 16.0f)) {
                throw new IOException("Non-finite or out-of-range vertex float at index " + i);
            }

            float nLen = (float) Math.sqrt((double) nx * nx + (double) ny * ny + (double) nz * nz);
            if (nLen > 1e-4f) {
                nx /= nLen;
                ny /= nLen;
                nz /= nLen;
            } else {
                nx = 0.0f;
                ny = 0.0f;
                nz = 1.0f;
            }

            vertices[base] = px;
            vertices[base + 1] = py;
            vertices[base + 2] = pz;
            vertices[base + 3] = nx;
            vertices[base + 4] = ny;
            vertices[base + 5] = nz;
            vertices[base + 6] = u;
            vertices[base + 7] = v;
        }

        short[] faceIndices = readCheckedIndices(bb, faceIcount, vcount, "face");
        short[] hairIndices = readCheckedIndices(bb, hairIcount, vcount, "hair");
        short[] eyelashIndices = readCheckedIndices(bb, eyelashIcount, vcount, "eyelash");

        return new MeshData(
            version,
            vcount,
            faceIcount,
            hairIcount,
            eyelashIcount,
            flags,
            vertices,
            faceIndices,
            hairIndices,
            eyelashIndices
        );
    }

    private static short[] readCheckedIndices(ByteBuffer bb, int count, int vcount, String label) throws IOException {
        short[] out = new short[count];
        for (int i = 0; i < count; i++) {
            short s = bb.getShort();
            int unsignedIdx = s & 0xFFFF;
            if (unsignedIdx >= vcount) {
                throw new IOException("Out-of-range " + label + " index " + unsignedIdx + " >= vcount " + vcount);
            }
            out[i] = s;
        }
        return out;
    }

    // =========================================================================
    // Pure-Java Column-Major Matrix, Camera & Tone Math (Host-Testable!)
    // =========================================================================

    public static float wrapYaw(float deg) {
        if (!isFinite(deg)) {
            return DEFAULT_YAW_DEG;
        }
        float d = deg % 360.0f;
        if (d > 180.0f) {
            d -= 360.0f;
        } else if (d < -180.0f) {
            d += 360.0f;
        }
        return d;
    }

    public static float clampPitch(float deg) {
        if (!isFinite(deg)) {
            return DEFAULT_PITCH_DEG;
        }
        return clampFloat(deg, MIN_PITCH_DEG, MAX_PITCH_DEG);
    }

    public static float clampZoom(float z) {
        if (!isFinite(z)) {
            return DEFAULT_ZOOM;
        }
        return clampFloat(z, MIN_ZOOM, MAX_ZOOM);
    }

    public static void buildPerspectiveMatrix(float[] m, float fovYDeg, float aspect, float zNear, float zFar) {
        float safeAspect = (isFinite(aspect) && aspect > 0.05f) ? aspect : 1.0f;
        float f = 1.0f / (float) Math.tan(Math.toRadians(fovYDeg) * 0.5);
        float rangeRecip = 1.0f / (zNear - zFar);
        for (int i = 0; i < 16; i++) {
            m[i] = 0.0f;
        }
        m[0] = f / safeAspect;
        m[5] = f;
        m[10] = (zFar + zNear) * rangeRecip;
        m[11] = -1.0f;
        m[14] = 2.0f * zFar * zNear * rangeRecip;
    }

    public static void buildLookAtMatrix(
        float[] m,
        float eyeX, float eyeY, float eyeZ,
        float centerX, float centerY, float centerZ,
        float upX, float upY, float upZ
    ) {
        float fx = centerX - eyeX;
        float fy = centerY - eyeY;
        float fz = centerZ - eyeZ;
        float rlf = 1.0f / (float) Math.sqrt(fx * fx + fy * fy + fz * fz);
        fx *= rlf;
        fy *= rlf;
        fz *= rlf;

        // s = f x up
        float sx = fy * upZ - fz * upY;
        float sy = fz * upX - fx * upZ;
        float sz = fx * upY - fy * upX;
        float rls = 1.0f / (float) Math.sqrt(sx * sx + sy * sy + sz * sz);
        sx *= rls;
        sy *= rls;
        sz *= rls;

        // u = s x f
        float ux = sy * fz - sz * fy;
        float uy = sz * fx - sx * fz;
        float uz = sx * fy - sy * fx;

        m[0] = sx;
        m[1] = ux;
        m[2] = -fx;
        m[3] = 0.0f;

        m[4] = sy;
        m[5] = uy;
        m[6] = -fy;
        m[7] = 0.0f;

        m[8] = sz;
        m[9] = uz;
        m[10] = -fz;
        m[11] = 0.0f;

        m[12] = -(sx * eyeX + sy * eyeY + sz * eyeZ);
        m[13] = -(ux * eyeX + uy * eyeY + uz * eyeZ);
        m[14] = (fx * eyeX + fy * eyeY + fz * eyeZ);
        m[15] = 1.0f;
    }

    /**
     * Builds column-major Model = RotateX(pitchDeg) * RotateY(yawDeg).
     * Horizontal drag orbits smoothly around the vertical head axis (+Y).
     */
    public static void buildModelMatrix(float[] m, float yawDeg, float pitchDeg) {
        double yr = Math.toRadians(yawDeg);
        double pr = Math.toRadians(pitchDeg);
        float cy = (float) Math.cos(yr);
        float sy = (float) Math.sin(yr);
        float cp = (float) Math.cos(pr);
        float sp = (float) Math.sin(pr);

        // Column 0
        m[0] = cy;
        m[1] = sp * sy;
        m[2] = -cp * sy;
        m[3] = 0.0f;

        // Column 1
        m[4] = 0.0f;
        m[5] = cp;
        m[6] = sp;
        m[7] = 0.0f;

        // Column 2
        m[8] = sy;
        m[9] = -sp * cy;
        m[10] = cp * cy;
        m[11] = 0.0f;

        // Column 3
        m[12] = 0.0f;
        m[13] = 0.0f;
        m[14] = 0.0f;
        m[15] = 1.0f;
    }

    public static void multiplyMat4(float[] out, float[] lhs, float[] rhs) {
        for (int col = 0; col < 4; col++) {
            int c4 = col * 4;
            float r0 = rhs[c4];
            float r1 = rhs[c4 + 1];
            float r2 = rhs[c4 + 2];
            float r3 = rhs[c4 + 3];
            out[c4]     = lhs[0] * r0 + lhs[4] * r1 + lhs[8]  * r2 + lhs[12] * r3;
            out[c4 + 1] = lhs[1] * r0 + lhs[5] * r1 + lhs[9]  * r2 + lhs[13] * r3;
            out[c4 + 2] = lhs[2] * r0 + lhs[6] * r1 + lhs[10] * r2 + lhs[14] * r3;
            out[c4 + 3] = lhs[3] * r0 + lhs[7] * r1 + lhs[11] * r2 + lhs[15] * r3;
        }
    }

    public static void extractUpperLeftMat3(float[] out3, float[] m4) {
        out3[0] = m4[0];
        out3[1] = m4[1];
        out3[2] = m4[2];
        out3[3] = m4[4];
        out3[4] = m4[5];
        out3[5] = m4[6];
        out3[6] = m4[8];
        out3[7] = m4[9];
        out3[8] = m4[10];
    }

    /**
     * Exact CPU mirror of the GLSL applyTone() function for host-side verification
     * against face_editor_backend.py adjust_image_tone().
     */
    public static float[] applyToneCpu(float r, float g, float b, float brightness, float contrast, float warmth, float saturation) {
        float cGain = 1.0f + contrast * 0.65f;
        float bShift = brightness * (96.0f / 255.0f);
        float mid = 128.0f / 255.0f;
        float cr = clampFloat((r - mid) * cGain + mid + bShift + warmth * (34.0f / 255.0f), 0.0f, 1.0f);
        float cg = clampFloat((g - mid) * cGain + mid + bShift + warmth * (8.0f / 255.0f), 0.0f, 1.0f);
        float cb = clampFloat((b - mid) * cGain + mid + bShift - warmth * (34.0f / 255.0f), 0.0f, 1.0f);
        float luma = cr * (54.0f / 256.0f) + cg * (183.0f / 256.0f) + cb * (19.0f / 256.0f);
        float sGain = 1.0f + saturation;
        return new float[]{
            clampFloat(luma + (cr - luma) * sGain, 0.0f, 1.0f),
            clampFloat(luma + (cg - luma) * sGain, 0.0f, 1.0f),
            clampFloat(luma + (cb - luma) * sGain, 0.0f, 1.0f)
        };
    }

    private static FloatBuffer toDirectFloatBuffer(float[] arr) {
        ByteBuffer bb = ByteBuffer.allocateDirect(arr.length * 4).order(ByteOrder.nativeOrder());
        FloatBuffer fb = bb.asFloatBuffer();
        fb.put(arr);
        fb.position(0);
        return fb;
    }

    private static ShortBuffer toDirectShortBuffer(short[] arr) {
        ByteBuffer bb = ByteBuffer.allocateDirect(arr.length * 2).order(ByteOrder.nativeOrder());
        ShortBuffer sb = bb.asShortBuffer();
        sb.put(arr);
        sb.position(0);
        return sb;
    }

    private static boolean isFinite(float v) {
        return !Float.isNaN(v) && !Float.isInfinite(v);
    }

    private static boolean isFinitePositive(float v) {
        return isFinite(v) && v > 0.0f;
    }

    private static boolean isFiniteInRange(float v, float lo, float hi) {
        return isFinite(v) && v >= lo && v <= hi;
    }

    private static float clampFloat(float v, float lo, float hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static void recycleQuiet(Bitmap bmp) {
        if (bmp != null && !bmp.isRecycled()) {
            try {
                bmp.recycle();
            } catch (Throwable ignored) {
            }
        }
    }
}
