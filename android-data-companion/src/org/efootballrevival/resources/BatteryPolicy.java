package org.efootballrevival.resources;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.widget.Toast;

import java.util.Locale;

final class BatteryPolicy {

    private static boolean launch(Activity activity, Intent intent) {
        try {
            activity.startActivity(intent);
            return true;
        } catch (ActivityNotFoundException | SecurityException e) {
            return false;
        }
    }

    static void open(Activity activity) {
        String pkg = activity.getPackageName();
        String label = activity.getApplicationInfo().loadLabel(activity.getPackageManager()).toString();
        String vendor = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);

        if (vendor.contains("xiaomi") || vendor.contains("redmi") || vendor.contains("poco")) {
            String[][] miuiTargets = new String[][]{
                    {"com.miui.powerkeeper", "com.miui.powerkeeper.ui.HiddenAppsConfigActivity"},
                    {"com.miui.securitycenter", "com.miui.powerkeeper.ui.HiddenAppsConfigActivity"},
                    {"com.miui.securitycenter", "com.miui.powercenter.hiddenapps.HiddenAppsConfigActivity"}
            };
            int uid = activity.getApplicationInfo().uid;
            for (String[] target : miuiTargets) {
                Intent i = new Intent();
                i.setComponent(new ComponentName(target[0], target[1]));
                i.putExtra("package_name", pkg);
                i.putExtra("package_label", label);
                i.putExtra("pkg", pkg);
                i.putExtra("packageName", pkg);
                i.putExtra("uid", uid);
                if (launch(activity, i)) {
                    return;
                }
            }

            Intent legacy = new Intent();
            legacy.setClassName("com.miui.securitycenter", "com.miui.powercenter.legacypowerrank.PowerDetailActivity");
            legacy.putExtra("package_name", pkg);
            legacy.putExtra("title", label);
            legacy.putExtra("uid", uid);
            legacy.putExtra("UserId", uid / 100000);
            legacy.putExtra("drainType", 6);
            legacy.putExtra("showMenus", false);
            if (launch(activity, legacy)) {
                return;
            }
        }

        Intent req = new Intent(
                "android.settings.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
                Uri.parse("package:" + pkg)
        );
        req.setPackage("com.android.settings");
        if (launch(activity, req)) {
            return;
        }

        Toast.makeText(
                activity,
                "Open Battery settings in App Info and select 'Unrestricted'.",
                Toast.LENGTH_LONG
        ).show();
        Intent details = new Intent(
                "android.settings.APPLICATION_DETAILS_SETTINGS",
                Uri.parse("package:" + pkg)
        );
        launch(activity, details);
    }
}
