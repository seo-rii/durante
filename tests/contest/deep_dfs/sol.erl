-module(sol).
-export([main/0]).

-define(MOD, 1000000007).

main() ->
    ok = io:setopts(standard_io, [binary]),
    Input = read_all([]),
    {N, Rest} = integer(Input),
    Head = atomics:new(N, []),
    Edges = {atomics:new(2 * N, []), atomics:new(2 * N, [])},
    read_edges(N - 1, Rest, Head, Edges),
    {Depth, Sum} = dfs([{1, 0, 0, 1}], Head, Edges, 0, 0),
    io:format("~B ~B~n", [Depth, Sum]).

read_all(Rev) ->
    case file:read(standard_io, 65536) of
        {ok, Data} -> read_all([Data | Rev]);
        eof -> iolist_to_binary(lists:reverse(Rev))
    end.

integer(<<C, Rest/binary>>) when C =< 32 -> integer(Rest);
integer(Data) -> digits(Data, 0).

digits(<<C, Rest/binary>>, Acc) when C >= $0, C =< $9 ->
    digits(Rest, Acc * 10 + C - $0);
digits(Rest, Acc) -> {Acc, Rest}.

read_edges(0, _, _, _) -> ok;
read_edges(I, Input, Head, Edges) ->
    {U, R1} = integer(Input),
    {V, R2} = integer(R1),
    add_edge(2 * I - 1, U, V, Head, Edges),
    add_edge(2 * I, V, U, Head, Edges),
    read_edges(I - 1, R2, Head, Edges).

add_edge(I, U, V, Head, {To, Next}) ->
    atomics:put(To, I, V),
    atomics:put(Next, I, atomics:get(Head, U)),
    atomics:put(Head, U, I).

% Adding all root-to-node path sums counts each label once per descendant.
dfs([], _, _, MaxDepth, Sum) -> {MaxDepth, Sum};
dfs([{U, Parent, Depth, PathSum} | Rest], Head, Edges, MaxDepth, Sum) ->
    Stack = children(atomics:get(Head, U), U, Parent, Depth, PathSum, Edges, Rest),
    dfs(Stack, Head, Edges, max(MaxDepth, Depth), (Sum + PathSum) rem ?MOD).

children(0, _, _, _, _, _, Stack) -> Stack;
children(I, U, Parent, Depth, PathSum, {To, Next} = Edges, Stack) ->
    V = atomics:get(To, I),
    Pending = case V =:= Parent of
        true -> Stack;
        false -> [{V, U, Depth + 1, (PathSum + V) rem ?MOD} | Stack]
    end,
    children(atomics:get(Next, I), U, Parent, Depth, PathSum, Edges, Pending).
