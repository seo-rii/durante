-module(sol).
-export([main/0]).

main() ->
    ok = io:setopts(standard_io, [binary]),
    Input = read_all([]),
    [Header, Body] = binary:split(Input, <<"\n">>),
    [Height, Width] = [binary_to_integer(X) || X <- binary:split(Header, <<" ">>, [global])],
    Stride = Width + 2,
    Border = binary:copy(<<"#">>, Stride),
    Rows = binary:split(Body, <<"\n">>, [global, trim]),
    Grid = iolist_to_binary([Border, [[$#, Row, $#] || Row <- Rows], Border]),
    Start = Stride + 1,
    Goal = Height * Stride + Width,
    Dist = atomics:new(byte_size(Grid), []),
    Reach = case binary:at(Grid, Start) of
        $. ->
            % Store distance + 1 so zero means unvisited.
            atomics:put(Dist, Start + 1, 1),
            bfs(queue:in(Start, queue:new()), Grid, Dist, Stride, 0);
        $# -> 0
    end,
    io:format("~B ~B~n", [atomics:get(Dist, Goal + 1) - 1, Reach]).

read_all(Rev) ->
    case file:read(standard_io, 65536) of
        {ok, Data} -> read_all([Data | Rev]);
        eof -> iolist_to_binary(lists:reverse(Rev))
    end.

bfs(Queue, Grid, Dist, Stride, Count) ->
    case queue:out(Queue) of
        {empty, _} -> Count;
        {{value, Pos}, Rest} ->
            NextDist = atomics:get(Dist, Pos + 1) + 1,
            Q1 = visit(Pos - Stride, Grid, Dist, NextDist, Rest),
            Q2 = visit(Pos + Stride, Grid, Dist, NextDist, Q1),
            Q3 = visit(Pos - 1, Grid, Dist, NextDist, Q2),
            Q4 = visit(Pos + 1, Grid, Dist, NextDist, Q3),
            bfs(Q4, Grid, Dist, Stride, Count + 1)
    end.

visit(Pos, Grid, Dist, NextDist, Queue) ->
    case binary:at(Grid, Pos) =:= $. andalso atomics:get(Dist, Pos + 1) =:= 0 of
        true ->
            atomics:put(Dist, Pos + 1, NextDist),
            queue:in(Pos, Queue);
        false -> Queue
    end.
