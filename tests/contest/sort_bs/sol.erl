-module(sol).
-export([main/0]).

main() ->
    io:setopts(standard_io, [binary]),
    [NBin, _QBin | Tokens] = binary:split(read_all([]), [<<" ">>, <<"\n">>, <<"\r">>, <<"\t">>],
                                           [global, trim_all]),
    N = binary_to_integer(NBin),
    {Values, Queries} = lists:split(N, Tokens),
    Sorted = list_to_tuple(lists:sort([binary_to_integer(V) || V <- Values])),
    Answers = [[integer_to_binary(upper_bound(Sorted, binary_to_integer(Q), 0, N)), $\n] || Q <- Queries],
    io:put_chars(Answers).

read_all(Rev) ->
    case file:read(standard_io, 65536) of
        {ok, Data} -> read_all([Data | Rev]);
        eof -> iolist_to_binary(lists:reverse(Rev))
    end.

upper_bound(_, _, Lo, Lo) ->
    Lo;
upper_bound(Sorted, Query, Lo, Hi) ->
    Mid = (Lo + Hi) div 2,
    case element(Mid + 1, Sorted) =< Query of
        true -> upper_bound(Sorted, Query, Mid + 1, Hi);
        false -> upper_bound(Sorted, Query, Lo, Mid)
    end.
