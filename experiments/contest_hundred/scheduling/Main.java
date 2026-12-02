import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Arrays;
import java.util.Comparator;
import java.util.StringTokenizer;

public class Main {
    record Interval(int start, int end) {}

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in));
        int n = Integer.parseInt(input.readLine());
        var intervals = new Interval[n];
        for (int i = 0; i < n; i++) {
            var row = new StringTokenizer(input.readLine());
            intervals[i] = new Interval(Integer.parseInt(row.nextToken()), Integer.parseInt(row.nextToken()));
        }
        Arrays.sort(intervals, Comparator.comparingInt(Interval::end));
        int end = Integer.MIN_VALUE;
        int count = 0;
        for (var interval : intervals) {
            if (interval.start >= end) {
                count++;
                end = interval.end;
            }
        }
        System.out.println(count);
    }
}
