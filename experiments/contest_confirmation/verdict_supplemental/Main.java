import sun.misc.Unsafe;

public class Main {
    public static void main(String[] args) throws Exception {
        if (System.in.read() == 'e') {
            throw new IllegalStateException("intentional verdict fixture");
        }
        // Touch off-heap pages so the judge's RSS limit, not the Java heap limit, is exercised.
        var field = Unsafe.class.getDeclaredField("theUnsafe");
        field.setAccessible(true);
        var memory = (Unsafe) field.get(null);
        long bytes = 192L * 1024 * 1024;
        long address = memory.allocateMemory(bytes);
        try {
            memory.setMemory(address, bytes, (byte) 7);
            Thread.sleep(250);
            if (memory.getByte(address + bytes - 1) != 7) {
                throw new IllegalStateException("allocation did not remain resident");
            }
        } finally {
            memory.freeMemory(address);
        }
    }
}
