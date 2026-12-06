# C# code for windows executable

# Includes:
program.cs
LargeFileScanner.csproj
app.manifest

# When changes are made run:
dotnet publish -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true
