package org.efootballrevival.runtimeprobe;

import java.util.Locale;

public final class EditorSearch {
    private EditorSearch() {
    }

    public static boolean catalogMatches(
        String query,
        String haystack,
        int positionFilter,
        int playerPosition,
        String cardTypeFilter,
        String cardTypeLabel
    ) {
        if (positionFilter >= 0 && positionFilter != playerPosition) {
            return false;
        }
        String filter = cardTypeFilter == null ? "" : cardTypeFilter;
        String label = cardTypeLabel == null ? "" : cardTypeLabel;
        if (!filter.isEmpty() && !filter.equals(label)) {
            return false;
        }
        return matches(query, haystack, 0, false, false, false);
    }

    public static boolean matches(
        String query,
        String haystack,
        int scope,
        boolean currentSquad,
        boolean inSquad,
        boolean warehouse
    ) {
        if ((scope == 1 && !currentSquad)
            || (scope == 2 && !inSquad)
            || (scope == 3 && !warehouse)
            || (scope == 4 && (inSquad || warehouse))) {
            return false;
        }
        String safeHaystack = haystack == null ? "" : haystack.toLowerCase(Locale.ROOT);
        String normalizedQuery = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        if (normalizedQuery.isEmpty()) {
            return true;
        }
        String[] tokens = normalizedQuery.split("\\s+");
        for (int i = 0; i < tokens.length; i++) {
            String token = tokens[i];
            if (!token.isEmpty() && !safeHaystack.contains(token)) {
                return false;
            }
        }
        return true;
    }
}
