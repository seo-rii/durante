-module(sol).
-export([main/0]).

main() ->
    io:setopts(standard_io, [binary]),
    Text = read_line(),
    Pattern = read_line(),
    M = byte_size(Pattern),
    Failure = atomics:new(M, [{signed, false}]),
    build(1, 0, Pattern, Failure),
    {Count, Total} = search(Text, 1, Pattern, Failure, M, 0, 0, 0),
    io:format("~B ~B~n", [Count, Total]).

read_line() ->
    [Line | _] = binary:split(io:get_line(""), [<<"\r">>, <<"\n">>]),
    Line.

build(I, _, Pattern, _) when I == byte_size(Pattern) ->
    ok;
build(I, Matched, Pattern, Failure) ->
    Next = advance(binary:at(Pattern, I), Matched, Pattern, Failure),
    atomics:put(Failure, I + 1, Next),
    build(I + 1, Next, Pattern, Failure).

advance(Char, Matched, Pattern, Failure) ->
    case binary:at(Pattern, Matched) of
        Char -> Matched + 1;
        _ when Matched > 0 -> advance(Char, atomics:get(Failure, Matched), Pattern, Failure);
        _ -> 0
    end.

search(<<>>, _, _, _, _, _, Count, Total) ->
    {Count, Total};
search(<<Char, Rest/binary>>, Pos, Pattern, Failure, M, Matched, Count, Total) ->
    case advance(Char, Matched, Pattern, Failure) of
        M -> search(Rest, Pos + 1, Pattern, Failure, M, atomics:get(Failure, M),
                    Count + 1, Total + Pos - M + 1);
        Next -> search(Rest, Pos + 1, Pattern, Failure, M, Next, Count, Total)
    end.
