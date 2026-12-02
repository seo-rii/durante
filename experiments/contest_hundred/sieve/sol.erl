-module(sol).
-export([main/0]).

main() ->
    {ok, [Limit]} = io:fread("", "~d"),
    Composite = atomics:new(Limit, [{signed, false}]),
    sieve(2, Limit, Composite),
    io:format("~B~n", [count(2, Limit, Composite, 0)]).

sieve(P, Limit, _) when P * P > Limit -> ok;
sieve(P, Limit, Composite) ->
    case atomics:get(Composite, P) of
        0 -> mark(P * P, P, Limit, Composite);
        _ -> ok
    end,
    sieve(P + 1, Limit, Composite).

mark(N, _, Limit, _) when N > Limit -> ok;
mark(N, P, Limit, Composite) ->
    atomics:put(Composite, N, 1),
    mark(N + P, P, Limit, Composite).

count(N, Limit, _, Acc) when N > Limit -> Acc;
count(N, Limit, Composite, Acc) ->
    count(N + 1, Limit, Composite, Acc + 1 - atomics:get(Composite, N)).
