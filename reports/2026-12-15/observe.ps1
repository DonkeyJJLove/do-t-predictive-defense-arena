# MOON pilot. No host configuration changes, no log contents, no remote model.
$ErrorActionPreference='Stop'
$flags=@($null,$null,$null,$null,$null,$null)
try {
  $m=Get-MpComputerStatus
  $flags[0]=$m.AMServiceEnabled
  $flags[1]=$m.AntivirusEnabled
  $flags[2]=$m.RealTimeProtectionEnabled
  if ($m.DefenderSignaturesOutOfDate -is [bool]) {$flags[3]=!$m.DefenderSignaturesOutOfDate}
} catch {}
try { $flags[4]=((Get-Service EventLog).Status -eq 'Running') } catch {}
try { $flags[5]=(Get-WinEvent -ListLog 'Microsoft-Windows-Windows Defender/Operational').IsEnabled } catch {}
$expected=0
$rows=for ($i=0;$i -lt $flags.Count;$i++){
  if($flags[$i] -isnot [bool]){$flags[$i]=$null;if($expected -eq 0){$expected=-1}}
  elseif (!$flags[$i] -and $expected -le 0){$expected=$i+1}
  ,@(($i+1),$true,$flags[$i])
}
$sample=[DateTime]::UtcNow.ToString('o')
$reviews=foreach($port in @(18772,8772)){
 $label=if($port -eq 18772){'bielik'}else{'gpt-oss'}
 $root="http://127.0.0.1:$port/v1"
 $row=$null
 $watch=[Diagnostics.Stopwatch]::StartNew()
 try{
  $id=(Invoke-RestMethod "$root/models" -MaximumRedirection 0 -TimeoutSec 5).data[0].id
  if(!$id){throw 'no model'}
  $req=@{model=$id;temperature=0;seed=20261215;max_tokens=512;reasoning_effort='low'
    messages=@(@{role='system';content='Each row is [ID,expected,actual]. Output the ID of the FIRST explicit false actual. If none are false but any are null, return -1. Otherwise return 0. Output just {"row":integer}.'},@{role='user';content=(ConvertTo-Json -InputObject $rows -Compress)})
    response_format=@{type='json_schema';json_schema=@{name='observation';strict=$true;schema=@{type='object';properties=@{row=@{type='integer'}};required=@('row');additionalProperties=$false}}}}
  $res=Invoke-RestMethod "$root/chat/completions" -MaximumRedirection 0 -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes(($req|ConvertTo-Json -Depth 12 -Compress))) -TimeoutSec 40
  $c=$res.choices[0]
  if($c.finish_reason -eq 'stop' -and $res.model -eq $id -and $c.message.content -cmatch '^\s*\{\s*"row"\s*:\s*(-1|[0-6])\s*\}\s*$'){$row=[int]$Matches[1]}
 }catch{}
 [pscustomobject]@{alias=$label;row=$row;matched=($null -ne $row -and $row -eq $expected);wall_ms=$watch.ElapsedMilliseconds}
}
$reviewRequired=($expected -ne 0 -or ($flags -contains $null) -or @($reviews|Where-Object {!$_.matched}).Count -gt 0)
[pscustomobject]@{utc=$sample;signals=$flags;reference=$expected;models=$reviews;review_required=$reviewRequired;scope='health_only'}|ConvertTo-Json -Depth 6 -Compress
