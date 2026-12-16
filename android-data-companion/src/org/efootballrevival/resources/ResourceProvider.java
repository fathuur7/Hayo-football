package org.efootballrevival.resources;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;

import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Locale;

public final class ResourceProvider extends ContentProvider {

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public Bundle call(String method, String arg, Bundle extras) {
        if ("import_complete".equals(method) && arg != null) {
            try {
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                try (InputStream in = getContext().getAssets().open("resource-bootstrap/manifest.tsv")) {
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        md.update(buf, 0, n);
                    }
                }
                StringBuilder hex = new StringBuilder();
                for (byte b : md.digest()) {
                    hex.append(String.format(Locale.ROOT, "%02x", b & 0xff));
                }
                if (hex.toString().equals(arg)) {
                    getContext()
                            .getSharedPreferences("import-receipt", 0)
                            .edit()
                            .putString("manifest", arg)
                            .putLong("completed", System.currentTimeMillis())
                            .commit();
                    Bundle out = new Bundle();
                    out.putBoolean("complete", true);
                    return out;
                }
                throw new IllegalArgumentException("resource version mismatch");
            } catch (IOException | NoSuchAlgorithmException e) {
                throw new IllegalStateException(e);
            }
        }
        throw new IllegalArgumentException("unknown receipt");
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if ("r".equals(mode)
                && "/resources".equals(uri.getPath())
                && "com.efootball.revival.resources.files".equals(uri.getAuthority())
                && uri.getQuery() == null) {
            final InputStream assetStream;
            try {
                assetStream = getContext().getAssets().open("resource-bootstrap/resources.zip");
            } catch (IOException e) {
                throw new FileNotFoundException("resource asset missing");
            }

            final ParcelFileDescriptor[] pipe;
            try {
                pipe = ParcelFileDescriptor.createReliablePipe();
            } catch (IOException e) {
                try {
                    assetStream.close();
                } catch (IOException ignored) {
                }
                throw new FileNotFoundException("resource stream unavailable");
            }

            Thread worker = new Thread(() -> {
                try (InputStream in = assetStream;
                     OutputStream out = new ParcelFileDescriptor.AutoCloseOutputStream(pipe[1])) {
                    byte[] buf = new byte[1024 * 1024];
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        out.write(buf, 0, n);
                    }
                } catch (IOException e) {
                    try {
                        pipe[1].closeWithError("resource stream interrupted");
                    } catch (IOException ignored) {
                    }
                }
            }, "offline-resource-pipe");
            worker.start();
            return pipe[0];
        }
        throw new FileNotFoundException("unknown resource");
    }

    @Override
    public String getType(Uri uri) {
        return "application/zip";
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("read only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read only");
    }
}
