-module(sol).
-export([main/0]).

main() ->
    io:setopts(standard_io, [binary]),
    [NBin, _QBin | Tokens] = binary:split(read_all([]), [<<" ">>, <<"\n">>, <<"\r">>, <<"\t">>],
                                           [global, trim_all]),
    N = binary_to_integer(NBin),
    Tree = atomics:new(N, [{signed, true}]),
    Ops = build(Tree, 1, N, Tokens),
    Answers = queries(Ops, Tree, N, []),
    io:put_chars([lists:join($\n, lists:reverse(Answers)), $\n]).

read_all(Rev) ->
    case file:read(standard_io, 65536) of
        {ok, Data} -> read_all([Data | Rev]);
        eof -> iolist_to_binary(lists:reverse(Rev))
    end.

build(_, I, N, Tokens) when I > N ->
    Tokens;
build(Tree, I, N, [Value | Rest]) ->
    Sum = atomics:add_get(Tree, I, binary_to_integer(Value)),
    Parent = I + (I band -I),
    if Parent =< N -> atomics:add(Tree, Parent, Sum); true -> ok end,
    build(Tree, I + 1, N, Rest).

queries([], _, _, Rev) ->
    Rev;
queries([<<"1">>, Id, Value | Rest], Tree, N, Rev) ->
    add(Tree, binary_to_integer(Id), N, binary_to_integer(Value)),
    queries(Rest, Tree, N, Rev);
queries([<<"2">>, Lo, Hi | Rest], Tree, N, Rev) ->
    Sum = prefix(Tree, binary_to_integer(Hi), 0) - prefix(Tree, binary_to_integer(Lo) - 1, 0),
    queries(Rest, Tree, N, [integer_to_binary(Sum) | Rev]).

add(_, I, N, _) when I > N ->
    ok;
add(Tree, I, N, Value) ->
    atomics:add(Tree, I, Value),
    add(Tree, I + (I band -I), N, Value).

prefix(_, 0, Acc) ->
    Acc;
prefix(Tree, I, Acc) ->
    prefix(Tree, I - (I band -I), Acc + atomics:get(Tree, I)).
