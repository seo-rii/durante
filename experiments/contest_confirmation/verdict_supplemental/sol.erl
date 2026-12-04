-module(sol).
-export([main/0]).

main() ->
    case io:get_line("") of
        [$e | _] -> erlang:halt(29);
        _ -> resident()
    end.

resident() ->
    Data = binary:copy(<<7>>, 192 * 1024 * 1024),
    timer:sleep(250),
    7 = binary:at(Data, byte_size(Data) - 1),
    ok.
