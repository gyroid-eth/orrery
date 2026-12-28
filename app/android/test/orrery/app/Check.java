package orrery.app;

import java.math.BigInteger;
import java.security.KeyFactory;
import java.security.interfaces.*;
import java.security.spec.*;
import java.util.*;

/** What can be checked without a phone. The message and the keys are the example in RFC 8291. */
class Check {
    public static void main(String[] args) throws Exception {
        for (Object bad : List.of("0.4", List.of(1), -1, 1.1, Double.NaN, Double.POSITIVE_INFINITY))
            is(Computers.fraction(bad) == null);
        for (Number n : List.of(0, .45, 1)) is(n.equals(Computers.fraction(n)));
        is(Computers.fraction(null) == null && Computers.theme("blue") == null);
        is("dark".equals(Computers.theme("dark")) && "light".equals(Computers.theme("light")));
        is(Computers.retry("offline", "silent") && Computers.retry("failed", "name"));
        is(!Computers.retry("offline", "cancelled") && !Computers.retry("failed", "crash"));
        is(!Computers.retry("switching", "") && !Computers.retry("list", ""));
        String a = "https://one.example", b = "https://two.example", c = "https://three.example";
        is(Computers.list(a, "").equals(List.of(a)));
        is(Computers.list(b, a+"\n"+b+"\n"+c+"\n"+a).equals(List.of(b,a,c)));
        is(Computers.list(null, "").isEmpty());
        is(!Computers.matches(null, null) && !Computers.matches("new", "old") && Computers.matches("new","new"));
        Base64.Decoder raw = Base64.getUrlDecoder();
        byte[] mine = raw.decode("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"), auth = raw.decode("BTBZMqHH6r4Tts7J_aSIgg");
        byte[] body = raw.decode("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN");
        ECParameterSpec curve = ((ECPublicKey) Seal.pair().getPublic()).getParams();
        ECPrivateKey key = (ECPrivateKey) KeyFactory.getInstance("EC").generatePrivate(
                new ECPrivateKeySpec(new BigInteger(1, raw.decode("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94")), curve));
        is(Seal.open(body, key, mine, auth).equals("When I grow up, I want to be a watermelon"));
        for (int i : new int[] {0, 30, 90, body.length - 1}) {
            byte[] changed = body.clone();
            changed[i] ^= 1;
            try { Seal.open(changed, key, mine, auth); is(false); } catch (java.security.GeneralSecurityException expected) { }
        }
        for (int i = 0; i < 300; i++) {  // Coordinates that start with a zero byte are shorter.
            ECPublicKey one = (ECPublicKey) Seal.pair().getPublic();
            byte[] point = Seal.point(one);
            is(point.length == 65 && point[0] == 4 && new BigInteger(1, Arrays.copyOfRange(point, 1, 33)).equals(one.getW().getAffineX())
                    && new BigInteger(1, Arrays.copyOfRange(point, 33, 65)).equals(one.getW().getAffineY()));
        }
        is(News.newer("2026.12.30", "2026.12.23") && News.newer("2026.12.23.1", "2026.12.23") && News.newer("2027.01.02", "2026.12.30.4"));
        is(!News.newer("2026.12.23", "2026.12.23") && !News.newer("2026.12.23", "2026.12.23.1") && !News.newer("2026.02.10", "2026.10.02"));
        System.out.println("ok");
    }

    private static void is(boolean right) { if (!right) throw new AssertionError(); }
}
