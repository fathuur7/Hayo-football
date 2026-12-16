package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.graphics.drawable.GradientDrawable;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;

public class SkillEditor {
    public static SkillEditor current;

    public JSONObject player;
    public JSONObject catalog;

    public int[] catalogIds;
    public String[] catalogLabels;
    public String[] spinnerOptions;

    public Set<Integer> originalInnateSkills = new HashSet<Integer>();
    public Set<Integer> selectedInnateSkills = new HashSet<Integer>();

    public List<Integer> originalAdditionalSkills = new ArrayList<Integer>();
    public List<Spinner> slotSpinners = new ArrayList<Spinner>();
    public LinearLayout slotsContainer;
    public TextView innateSummaryView;

    public SkillEditor(JSONObject playerObj, JSONObject catalogObj) {
        current = this;
        this.player = playerObj;
        this.catalog = catalogObj;

        try {
            JSONArray skillsCat = catalogObj.getJSONArray("skills");
            int len = skillsCat.length();
            catalogIds = new int[len];
            catalogLabels = new String[len];
            spinnerOptions = new String[len + 1];
            spinnerOptions[0] = "Empty / Clear Slot";

            for (int i = 0; i < len; i++) {
                JSONObject item = skillsCat.getJSONObject(i);
                int id = item.getInt("id");
                String label = UiStrings.t(item.getString("label"));
                catalogIds[i] = id;
                catalogLabels[i] = label;
                spinnerOptions[i + 1] = label + " \u00b7 " + id;
            }
        } catch (Exception e) {
            catalogIds = new int[0];
            catalogLabels = new String[0];
            spinnerOptions = new String[] { "Empty" };
        }

        JSONArray innateArr = playerObj.optJSONArray("innate_skills");
        if (innateArr != null) {
            for (int i = 0; i < innateArr.length(); i++) {
                int id = innateArr.optInt(i, -1);
                if (id >= 0) {
                    originalInnateSkills.add(id);
                    selectedInnateSkills.add(id);
                }
            }
        }

        JSONArray addArr = playerObj.optJSONArray("additional_skills");
        if (addArr != null) {
            for (int i = 0; i < addArr.length(); i++) {
                int id = addArr.optInt(i, -1);
                if (id >= 0 && id != 74) {
                    originalAdditionalSkills.add(id);
                }
            }
        }
    }

    private static int dp(Activity a, int i) {
        return (int) (i * a.getResources().getDisplayMetrics().density);
    }

    public void attach(final Activity a, LinearLayout parent) {
        parent.removeAllViews();
        parent.setPadding(dp(a, 8), dp(a, 8), dp(a, 8), dp(a, 16));

        // 1. Innate Player Skills
        LinearLayout innateCard = new LinearLayout(a);
        innateCard.setOrientation(LinearLayout.VERTICAL);
        innateCard.setPadding(dp(a, 12), dp(a, 12), dp(a, 12), dp(a, 12));
        GradientDrawable gd1 = new GradientDrawable();
        gd1.setColor(0xFF1E2638);
        gd1.setCornerRadius(dp(a, 12));
        gd1.setStroke(dp(a, 1), 0xFF3B4866);
        innateCard.setBackground(gd1);

        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        lp1.bottomMargin = dp(a, 12);
        innateCard.setLayoutParams(lp1);

        TextView innateTitle = new TextView(a);
        innateTitle.setText("Player Innate Skills");
        innateTitle.setTextSize(15);
        innateTitle.setTextColor(0xFFFFFFFF);
        innateCard.addView(innateTitle);

        TextView innateDesc = new TextView(a);
        innateDesc.setText("Dynamic innate skills with no 10-skill cap. Freely toggle any skills for this player.");
        innateDesc.setTextSize(12);
        innateDesc.setTextColor(0xFF8E9BAE);
        innateDesc.setPadding(0, dp(a, 4), 0, dp(a, 8));
        innateCard.addView(innateDesc);

        innateSummaryView = new TextView(a);
        innateSummaryView.setTextSize(12);
        innateSummaryView.setTextColor(0xFF4DD0E1);
        innateSummaryView.setPadding(0, 0, 0, dp(a, 8));
        updateInnateSummary();
        innateCard.addView(innateSummaryView);

        LinearLayout btnRowInnate = new LinearLayout(a);
        btnRowInnate.setOrientation(LinearLayout.HORIZONTAL);

        Button btnEditInnate = PlayerEditorPanel.action(a, "Edit Innate Skills");
        LinearLayout.LayoutParams lpBtn1 = new LinearLayout.LayoutParams(0, dp(a, 44), 1.0f);
        lpBtn1.rightMargin = dp(a, 4);
        btnEditInnate.setLayoutParams(lpBtn1);
        btnEditInnate.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showInnateSelectionDialog(a);
            }
        });
        btnRowInnate.addView(btnEditInnate);

        Button btnAllInnate = PlayerEditorPanel.action(a, "Enable All (74)");
        LinearLayout.LayoutParams lpBtn2 = new LinearLayout.LayoutParams(0, dp(a, 44), 1.0f);
        lpBtn2.leftMargin = dp(a, 4);
        btnAllInnate.setLayoutParams(lpBtn2);
        btnAllInnate.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                selectedInnateSkills.clear();
                for (int id : catalogIds) {
                    selectedInnateSkills.add(id);
                }
                updateInnateSummary();
                Toast.makeText(a, "All 74 innate skills enabled!", Toast.LENGTH_SHORT).show();
            }
        });
        btnRowInnate.addView(btnAllInnate);
        innateCard.addView(btnRowInnate);

        Button btnResetInnate = PlayerEditorPanel.action(a, "Reset Default Innate Skills");
        LinearLayout.LayoutParams lpBtnReset = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(a, 40)
        );
        lpBtnReset.topMargin = dp(a, 6);
        btnResetInnate.setLayoutParams(lpBtnReset);
        btnResetInnate.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                selectedInnateSkills.clear();
                selectedInnateSkills.addAll(originalInnateSkills);
                updateInnateSummary();
                Toast.makeText(a, "Innate skills restored to card defaults.", Toast.LENGTH_SHORT).show();
            }
        });
        innateCard.addView(btnResetInnate);

        parent.addView(innateCard);

        // 2. Additional Skills
        LinearLayout addCard = new LinearLayout(a);
        addCard.setOrientation(LinearLayout.VERTICAL);
        addCard.setPadding(dp(a, 12), dp(a, 12), dp(a, 12), dp(a, 12));
        GradientDrawable gd2 = new GradientDrawable();
        gd2.setColor(0xFF1E2638);
        gd2.setCornerRadius(dp(a, 12));
        gd2.setStroke(dp(a, 1), 0xFF3B4866);
        addCard.setBackground(gd2);

        TextView addTitle = new TextView(a);
        addTitle.setText("Additional Skills");
        addTitle.setTextSize(15);
        addTitle.setTextColor(0xFFFFFFFF);
        addCard.addView(addTitle);

        TextView addDesc = new TextView(a);
        addDesc.setText("Dynamic additional skill slots with no 10-slot cap. Add or remove slots anytime.");
        addDesc.setTextSize(12);
        addDesc.setTextColor(0xFF8E9BAE);
        addDesc.setPadding(0, dp(a, 4), 0, dp(a, 8));
        addCard.addView(addDesc);

        slotsContainer = new LinearLayout(a);
        slotsContainer.setOrientation(LinearLayout.VERTICAL);
        addCard.addView(slotsContainer);

        slotSpinners.clear();
        int initialCount = Math.max(5, originalAdditionalSkills.size());
        for (int i = 0; i < initialCount; i++) {
            int selectedSkillId = (i < originalAdditionalSkills.size()) ? originalAdditionalSkills.get(i) : -1;
            addSlotView(a, selectedSkillId);
        }

        LinearLayout btnRowAdd = new LinearLayout(a);
        btnRowAdd.setOrientation(LinearLayout.HORIZONTAL);
        btnRowAdd.setPadding(0, dp(a, 8), 0, 0);

        Button btnAddSlot = PlayerEditorPanel.action(a, "+ Add Slot");
        LinearLayout.LayoutParams lpAdd1 = new LinearLayout.LayoutParams(0, dp(a, 44), 1.0f);
        lpAdd1.rightMargin = dp(a, 4);
        btnAddSlot.setLayoutParams(lpAdd1);
        btnAddSlot.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                addSlotView(a, -1);
                Toast.makeText(a, "Added skill slot #" + slotSpinners.size(), Toast.LENGTH_SHORT).show();
            }
        });
        btnRowAdd.addView(btnAddSlot);

        Button btnRemoveSlot = PlayerEditorPanel.action(a, "- Remove Slot");
        LinearLayout.LayoutParams lpAdd2 = new LinearLayout.LayoutParams(0, dp(a, 44), 1.0f);
        lpAdd2.leftMargin = dp(a, 4);
        btnRemoveSlot.setLayoutParams(lpAdd2);
        btnRemoveSlot.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (slotSpinners.size() > 0) {
                    int lastIdx = slotSpinners.size() - 1;
                    slotSpinners.remove(lastIdx);
                    if (slotsContainer.getChildCount() >= 2) {
                        slotsContainer.removeViewAt(slotsContainer.getChildCount() - 1);
                        slotsContainer.removeViewAt(slotsContainer.getChildCount() - 1);
                    }
                    Toast.makeText(a, "Removed last slot.", Toast.LENGTH_SHORT).show();
                }
            }
        });
        btnRowAdd.addView(btnRemoveSlot);
        addCard.addView(btnRowAdd);

        Button btnClearAdd = PlayerEditorPanel.action(a, "Clear All Additional Slots");
        LinearLayout.LayoutParams lpClear = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(a, 40)
        );
        lpClear.topMargin = dp(a, 6);
        btnClearAdd.setLayoutParams(lpClear);
        btnClearAdd.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                for (Spinner sp : slotSpinners) {
                    sp.setSelection(0);
                }
                Toast.makeText(a, "Cleared all additional skill slots.", Toast.LENGTH_SHORT).show();
            }
        });
        addCard.addView(btnClearAdd);

        parent.addView(addCard);
    }

    private void addSlotView(Activity a, int initialSkillId) {
        int slotNumber = slotSpinners.size() + 1;
        TextView slotLabel = new TextView(a);
        slotLabel.setText("Additional Skill Slot " + slotNumber);
        slotLabel.setTextSize(12);
        slotLabel.setTextColor(0xFFB0BEC5);
        slotLabel.setPadding(0, dp(a, 6), 0, dp(a, 2));
        slotsContainer.addView(slotLabel);

        Spinner sp = PlayerEditorPanel.spinner(a, spinnerOptions);
        int selIdx = 0;
        if (initialSkillId >= 0) {
            for (int k = 0; k < catalogIds.length; k++) {
                if (catalogIds[k] == initialSkillId) {
                    selIdx = k + 1;
                    break;
                }
            }
        }
        sp.setSelection(selIdx);
        slotsContainer.addView(sp);
        slotSpinners.add(sp);
    }

    private void updateInnateSummary() {
        if (innateSummaryView == null) return;
        int count = selectedInnateSkills.size();
        if (count == 0) {
            innateSummaryView.setText("No active innate skills yet.");
            return;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("Active Innate Skills (").append(count).append("):\n");
        int shown = 0;
        for (int i = 0; i < catalogIds.length; i++) {
            if (selectedInnateSkills.contains(catalogIds[i])) {
                if (shown > 0) sb.append(", ");
                sb.append(catalogLabels[i]);
                shown++;
                if (shown >= 8 && count > 8) {
                    sb.append("... +").append(count - shown).append(" more");
                    break;
                }
            }
        }
        innateSummaryView.setText(sb.toString());
    }

    private void showInnateSelectionDialog(final Activity a) {
        int len = catalogIds.length;
        final boolean[] checkedItems = new boolean[len];
        CharSequence[] items = new CharSequence[len];

        for (int i = 0; i < len; i++) {
            checkedItems[i] = selectedInnateSkills.contains(catalogIds[i]);
            items[i] = catalogLabels[i] + " (" + catalogIds[i] + ")";
        }

        AlertDialog.Builder builder = new AlertDialog.Builder(a, android.R.style.Theme_Material_Dialog_Alert);
        builder.setTitle("Select Innate Skills (Dynamic)");
        builder.setMultiChoiceItems(items, checkedItems, new DialogInterface.OnMultiChoiceClickListener() {
            @Override
            public void onClick(DialogInterface dialog, int which, boolean isChecked) {
                checkedItems[which] = isChecked;
            }
        });
        builder.setPositiveButton("Save", new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface dialog, int which) {
                selectedInnateSkills.clear();
                for (int i = 0; i < checkedItems.length; i++) {
                    if (checkedItems[i]) {
                        selectedInnateSkills.add(catalogIds[i]);
                    }
                }
                updateInnateSummary();
                Toast.makeText(a, "Updated innate skills (" + selectedInnateSkills.size() + " active)", Toast.LENGTH_SHORT).show();
            }
        });
        builder.setNegativeButton("Cancel", null);
        builder.setNeutralButton("Select All", new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface dialog, int which) {
                selectedInnateSkills.clear();
                for (int id : catalogIds) {
                    selectedInnateSkills.add(id);
                }
                updateInnateSummary();
                Toast.makeText(a, "All 74 innate skills enabled!", Toast.LENGTH_SHORT).show();
            }
        });
        builder.show();
    }

    public void applyChanges(JSONObject changes) {
        try {
            List<Integer> sortedInnate = new ArrayList<Integer>(selectedInnateSkills);
            Collections.sort(sortedInnate);
            JSONArray innateArr = new JSONArray();
            for (int sid : sortedInnate) {
                innateArr.put(sid);
            }
            changes.put("innate_skills", innateArr);

            List<Integer> chosenAdditional = new ArrayList<Integer>();
            for (Spinner sp : slotSpinners) {
                int pos = sp.getSelectedItemPosition();
                if (pos > 0 && pos <= catalogIds.length) {
                    int sid = catalogIds[pos - 1];
                    if (!chosenAdditional.contains(sid)) {
                        chosenAdditional.add(sid);
                    }
                }
            }
            JSONArray addArr = new JSONArray();
            for (int sid : chosenAdditional) {
                addArr.put(sid);
            }
            changes.put("skills", addArr);
        } catch (Exception e) {
            e.printStackTrace();
        }
    }
}
