// The Windows wrapper hands control to the same Python launcher as the fallback path. Setup
// substitutes the local DLL path before compiling.
// Compiled by Windows setup using the .NET Framework compiler. CPython runs
// in this windowless process, so the tray and server share one JobForge PID.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("JobForge")]
[assembly: AssemblyProduct("JobForge")]
[assembly: AssemblyDescription("JobForge personal job search")]

internal static class JobForge {
    [DllImport(@"__PYTHON_DLL__", CallingConvention = CallingConvention.Cdecl,
        ExactSpelling = true)]
    private static extern int Py_Main(int argc,
        [In, MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);

    [STAThread]
    private static int Main(string[] options) {
        // Resolve the project from the executable so a shortcut can start JobForge from another
        // working directory.
        string exe = Assembly.GetExecutingAssembly().Location;
        string root = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(exe), "..", ".."));
        Directory.SetCurrentDirectory(root);
        string[] args = new string[] { exe, "-E", "-m", "server.launch" };
        // Setup runs this probe before selecting the wrapper. Verify the environment without
        // starting another server.
        if (options.Length == 1 && options[0] == "--check") {
            args = new string[] { exe, "-E", "-c",
                "import pathlib,sys,server.launch,server.main; " +
                "assert pathlib.Path(sys.prefix).resolve()==pathlib.Path('.venv').resolve(); " +
                "assert pathlib.Path(sys.executable).name.lower()=='jobforge.exe'" };
        } else if (options.Length == 1 &&
                   (options[0] == "--background" || options[0] == "--prepared" || options[0] == "stop")) {
            Array.Resize(ref args, args.Length + 1);
            args[args.Length - 1] = options[0];
        } else if (options.Length != 0) {
            return 2;
        }
        return Py_Main(args.Length, args);
    }
}
