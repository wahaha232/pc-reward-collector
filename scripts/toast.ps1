param(
    [Parameter(Mandatory = $false)][AllowEmptyString()][string]$Title = "",
    [Parameter(Mandatory = $false)][AllowEmptyString()][string]$Message = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Title) -and [string]::IsNullOrWhiteSpace($Message)) {
    exit 0
}

try {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null

    $safeTitle = if ($null -eq $Title) { "" } else { [System.Security.SecurityElement]::Escape($Title) }
    $safeMessage = if ($null -eq $Message) { "" } else { [System.Security.SecurityElement]::Escape($Message) }
    $template = @"
<toast duration="long">
  <visual>
    <binding template="ToastGeneric">
      <text>$safeTitle</text>
      <text>$safeMessage</text>
    </binding>
  </visual>
</toast>
"@

    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml($template)
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    # An unregistered AppID such as "Reward Collector" can be dropped silently by
    # Windows 10/11; Windows PowerShell's own AUMID is always registered.
    $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
