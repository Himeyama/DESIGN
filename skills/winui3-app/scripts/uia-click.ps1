param(
    [Parameter(Mandatory=$true)][string]$ProcessName,
    [ValidateSet('click','texts','count')][string]$Action = 'texts',
    [string]$Name
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$processes = @(Get-Process -Name $ProcessName -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero })
if ($processes.Count -ne 1) { throw "Expected one process with a main window; found $($processes.Count)." }
$window = [System.Windows.Automation.AutomationElement]::FromHandle($processes[0].MainWindowHandle)
if ($null -eq $window) { throw 'UI Automation window not found.' }
if ($Action -eq 'click') {
    if ([string]::IsNullOrWhiteSpace($Name)) { throw 'Name is required for click.' }
    $condition = [System.Windows.Automation.AndCondition]::new(
        [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $Name),
        [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button))
    $buttons = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
    if ($buttons.Count -ne 1) { throw "Expected one button named '$Name'; found $($buttons.Count)." }
    $button = $buttons[0]
    if (-not $button.Current.IsEnabled) { throw "Button '$Name' is disabled." }
    $pattern = $null
    if (-not $button.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) { throw "Button '$Name' does not support InvokePattern." }
    $pattern.Invoke()
    Write-Output "Invoked: $Name"
} else {
    $condition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)
    $elements = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
    if ($Action -eq 'count') { Write-Output $elements.Count }
    else { foreach ($element in $elements) { [PSCustomObject]@{ Name = $element.Current.Name; AutomationId = $element.Current.AutomationId } } }
}
