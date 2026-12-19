package main

import (
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
)

func queens(board, columns, left, right uint32) uint32 {
	if columns == board {
		return 1
	}
	available := board &^ (columns | left | right)
	var total uint32
	for available != 0 {
		bit := available & -available
		available ^= bit
		total += queens(board, columns|bit, (left|bit)<<1, (right|bit)>>1)
	}
	return total
}

func primeCount(n uint32) uint32 {
	prime := make([]byte, n+1)
	for i := range prime {
		prime[i] = 1
	}
	prime[0], prime[1] = 0, 0
	for p := uint32(2); p*p <= n; p++ {
		if prime[p] != 0 {
			for k := p * p; k <= n; k += p {
				prime[k] = 0
			}
		}
	}
	var total uint32
	for _, value := range prime {
		if value == 1 {
			total++
		}
	}
	return total
}

func main() {
	input, err := io.ReadAll(os.Stdin)
	fields := strings.Fields(string(input))
	if err != nil || len(fields) != 2 {
		os.Exit(1)
	}
	limits := [...]int{15, 64_000_000}
	mode, modeErr := strconv.Atoi(fields[0])
	size, sizeErr := strconv.Atoi(fields[1])
	if modeErr != nil || sizeErr != nil || mode < 0 || mode >= len(limits) || size < 1 || size > limits[mode] {
		os.Exit(1)
	}
	n := uint32(size)
	if mode == 0 {
		fmt.Println(queens((1<<n)-1, 0, 0, 0))
	} else {
		fmt.Println(primeCount(n))
	}
}
