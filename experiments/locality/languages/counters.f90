program counters
    use iso_fortran_env, only: int8, int32
    implicit none
    integer(int32) :: mode, n, answer
    integer :: status

    mode = -1
    n = 0
    read (*, *, iostat=status) mode, n
    if (status /= 0) stop 1, quiet=.true.
    if (n < 1) stop 1, quiet=.true.
    select case (mode)
    case (0)
        if (n > 15) stop 1, quiet=.true.
        answer = queens(shiftl(1_int32, n) - 1, 0_int32, 0_int32, 0_int32)
    case (1)
        if (n > 64000000) stop 1, quiet=.true.
        answer = prime_count(n)
    case default
        stop 1, quiet=.true.
    end select
    write (*, '(i0)') answer

contains

    recursive function queens(board, columns, left, right) result(total)
        integer(int32), value :: board, columns, left, right
        integer(int32) :: total, available, bit

        if (columns == board) then
            total = 1
            return
        end if
        available = iand(board, not(ior(columns, ior(left, right))))
        total = 0
        do while (available /= 0)
            bit = iand(available, -available)
            available = ieor(available, bit)
            total = total + queens(board, ior(columns, bit), &
                shiftl(ior(left, bit), 1), shiftr(ior(right, bit), 1))
        end do
    end function

    function prime_count(limit) result(total)
        integer(int32), intent(in) :: limit
        integer(int32) :: total, p, k
        integer(int8), allocatable :: prime(:)

        allocate(prime(0:limit))
        prime = 1_int8
        prime(0:1) = 0_int8
        p = 2
        do while (p * p <= limit)
            if (prime(p) /= 0) then
                do k = p * p, limit, p
                    prime(k) = 0_int8
                end do
            end if
            p = p + 1
        end do
        total = count(prime == 1_int8, kind=int32)
    end function
end program
