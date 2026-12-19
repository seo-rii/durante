program Counters;
{$mode objfpc}

function Queens(Board, Columns, Left, Right: LongWord): LongWord;
var
  Available, Bit: LongWord;
begin
  if Columns = Board then
    Exit(1);
  Available := Board and not (Columns or Left or Right);
  Result := 0;
  while Available <> 0 do
  begin
    Bit := Available and (-Available);
    Available := Available xor Bit;
    Inc(Result, Queens(Board, Columns or Bit,
                       (Left or Bit) shl 1, (Right or Bit) shr 1));
  end;
end;

function PrimeCount(N: LongWord): LongWord;
var
  Prime: array of Byte;
  P, K: LongWord;
begin
  SetLength(Prime, N + 1);
  FillChar(Prime[0], N + 1, 1);
  Prime[0] := 0;
  Prime[1] := 0;
  P := 2;
  while P * P <= N do
  begin
    if Prime[P] <> 0 then
    begin
      K := P * P;
      while K <= N do
      begin
        Prime[K] := 0;
        Inc(K, P);
      end;
    end;
    Inc(P);
  end;
  Result := 0;
  for K := 0 to N do
    Inc(Result, Prime[K]);
end;

var
  Mode, Size: Int64;
  Answer: LongWord;
begin
  {$I-}
  ReadLn(Mode, Size);
  {$I+}
  if (IOResult <> 0) or (Size < 1) or (Size > 64000000) then
    Halt(1);
  case Mode of
    0: begin
         if Size > 15 then
           Halt(1);
         Answer := Queens((LongWord(1) shl Size) - 1, 0, 0, 0);
       end;
    1: Answer := PrimeCount(LongWord(Size));
  else
    Halt(1);
  end;
  WriteLn(Answer);
end.
