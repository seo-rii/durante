-module(sol).
-export([main/0]).

main() ->
    io:setopts(standard_io, [binary]),
    A = read_line(),
    B = read_line(),
    LastRow = lists:foldl(fun(Char, Previous) ->
        next_row(Char, B, Previous, 0, 0, [])
    end, lists:duplicate(length(B), 0), A),
    Length = case LastRow of [] -> 0; _ -> lists:last(LastRow) end,
    io:format("~B~n", [Length]).

read_line() ->
    [Line | _] = binary:split(io:get_line(""), [<<"\r">>, <<"\n">>]),
    binary_to_list(Line).

next_row(_, [], [], _, _, Rev) ->
    lists:reverse(Rev);
next_row(Char, [Other | B], [Above | Previous], Diagonal, Left, Rev) ->
    Value = case Char =:= Other of
        true -> Diagonal + 1;
        false -> max(Above, Left)
    end,
    next_row(Char, B, Previous, Above, Value, [Value | Rev]).
