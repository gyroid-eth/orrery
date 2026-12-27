package orrery.app;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;

final class Computers {
    static Number fraction(Object value) {
        return value instanceof Number n && n.doubleValue() >= 0 && n.doubleValue() <= 1 ? n : null;
    }

    static String theme(Object value) {
        return "light".equals(value) || "dark".equals(value) ? (String) value : null;
    }

    static boolean retry(String step, String why) {
        return ("failed".equals(step) || "offline".equals(step)) && !"crash".equals(why) && !"cancelled".equals(why);
    }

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
