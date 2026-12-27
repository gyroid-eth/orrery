package orrery.app;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;

final class Computers {
    // Normalized origins never contain newlines. Import the previous single preference first.
    static List<String> list(String current, String saved) {
        LinkedHashSet<String> all = new LinkedHashSet<>();
        if (current != null) all.add(current);
        for (String origin : saved.split("\n")) if (!origin.isEmpty()) all.add(origin);
        return new ArrayList<>(all);
    }

    static boolean matches(String current, String from) {
        return current != null && current.equals(from);
    }
}
