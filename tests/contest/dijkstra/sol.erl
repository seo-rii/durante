-module(sol).
-export([main/0]).

main() ->
    ok = io:setopts(standard_io, [binary]),
    Input = read_all([]),
    {N, R1} = integer(Input),
    {M, R2} = integer(R1),
    % Each adjacency list is a chain of indices into compact edge arrays.
    Head = atomics:new(N, []),
    Capacity = max(1, M),
    Edges = {atomics:new(Capacity, []), atomics:new(Capacity, []), atomics:new(Capacity, [])},
    read_edges(M, R2, Head, Edges),
    Dist = atomics:new(N, []),
    atomics:put(Dist, 1, 1),
    {Reach, Sum} = shortest(gb_sets:singleton({0, 1}), Head, Edges, Dist, 0, 0),
    io:format("~B ~B ~B~n", [atomics:get(Dist, N) - 1, Reach, Sum]).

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
read_edges(I, Input, Head, {To, Weight, Next} = Edges) ->
    {U, R1} = integer(Input),
    {V, R2} = integer(R1),
    {W, R3} = integer(R2),
    atomics:put(To, I, V),
    atomics:put(Weight, I, W),
    atomics:put(Next, I, atomics:get(Head, U)),
    atomics:put(Head, U, I),
    read_edges(I - 1, R3, Head, Edges).

shortest(Queue, Head, Edges, Dist, Count, Sum) ->
    case gb_sets:is_empty(Queue) of
        true -> {Count, Sum};
        false ->
            {{D, U}, Rest} = gb_sets:take_smallest(Queue),
            case atomics:get(Dist, U) =:= D + 1 of
                true ->
                    Q = relax(atomics:get(Head, U), D, Edges, Dist, Rest),
                    shortest(Q, Head, Edges, Dist, Count + 1, Sum + D);
                false -> shortest(Rest, Head, Edges, Dist, Count, Sum)
            end
    end.

relax(0, _, _, _, Queue) -> Queue;
relax(I, D, {To, Weight, Next} = Edges, Dist, Queue) ->
    V = atomics:get(To, I),
    Candidate = D + atomics:get(Weight, I),
    Old = atomics:get(Dist, V),
    Q = case Old =:= 0 orelse Candidate + 1 < Old of
        true ->
            atomics:put(Dist, V, Candidate + 1),
            gb_sets:add({Candidate, V}, Queue);
        false -> Queue
    end,
    relax(atomics:get(Next, I), D, Edges, Dist, Q).
