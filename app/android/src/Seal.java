package orrery.app;

import java.math.BigInteger;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.interfaces.*;
import java.security.spec.*;
import java.util.*;
import javax.crypto.*;
import javax.crypto.spec.*;

/** Opens a Web Push message (RFC 8291). Only this phone and the computer that sent it hold the keys. */
final class Seal {
    static KeyPair pair() throws GeneralSecurityException {
        KeyPairGenerator make = KeyPairGenerator.getInstance("EC");
        make.initialize(new ECGenParameterSpec("secp256r1"));
        return make.generateKeyPair();
    }

    /** 4, x, y: the form that Web Push uses for a public key. */
    static byte[] point(ECPublicKey key) {
        byte[] out = new byte[65];
        out[0] = 4;
        int end = 33;
        for (BigInteger n : List.of(key.getW().getAffineX(), key.getW().getAffineY())) {
            byte[] b = n.toByteArray();
            int size = Math.min(32, b.length);
            System.arraycopy(b, b.length - size, out, end - size, size);
            end += 32;
        }
        return out;
    }

    private static byte[] mac(byte[] key, byte[]... parts) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        for (byte[] part : parts) mac.update(part);
        return mac.doFinal();
    }

    private static byte[] label(String text) { return (text + "\0").getBytes(StandardCharsets.US_ASCII); }

    static String open(byte[] body, ECPrivateKey mine, byte[] minePublic, byte[] auth) throws GeneralSecurityException {
        if (body.length < 104 || body.length > 8192 || body[20] != 65 || body[21] != 4) throw new GeneralSecurityException("form");
        ByteBuffer in = ByteBuffer.wrap(body);
        byte[] salt = new byte[16], theirs = new byte[65], one = {1};
        in.get(salt).position(21).get(theirs);
        ECPublicKeySpec point = new ECPublicKeySpec(new ECPoint(new BigInteger(1, Arrays.copyOfRange(theirs, 1, 33)),
                new BigInteger(1, Arrays.copyOfRange(theirs, 33, 65))), mine.getParams());
        KeyAgreement agree = KeyAgreement.getInstance("ECDH");
        agree.init(mine);
        agree.doPhase(KeyFactory.getInstance("EC").generatePublic(point), true);
        byte[] secret = mac(salt, mac(mac(auth, agree.generateSecret()), label("WebPush: info"), minePublic, theirs, one));
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,
                new SecretKeySpec(Arrays.copyOf(mac(secret, label("Content-Encoding: aes128gcm"), one), 16), "AES"),
                new GCMParameterSpec(128, Arrays.copyOf(mac(secret, label("Content-Encoding: nonce"), one), 12)));
        byte[] text = cipher.doFinal(body, in.position(), in.remaining());
        int end = text.length;
        while (end > 0 && text[end - 1] == 0) end--;
        if (end == 0 || text[end - 1] != 2) throw new GeneralSecurityException("end");
        return new String(text, 0, end - 1, StandardCharsets.UTF_8);
    }
}
