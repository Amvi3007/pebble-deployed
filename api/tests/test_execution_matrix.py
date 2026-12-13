"""Comprehensive multi-language execution and tracing test matrix for Pebble Playground."""

import os
import shutil
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.core.security import create_access_token
from backend.app.db.session import get_db
from backend.app.execution.runner import (
    execute_code,
    execute_cpp,
    execute_java,
    execute_python,
)
from backend.app.main import create_app
from backend.app.models.user import User
from backend.app.services.video_service import VideoService


def _is_java_usable() -> bool:
    if not (shutil.which("javac") and shutil.which("java")):
        return False
    probe = execute_java(
        'public class Main { public static void main(String[] args) { System.out.println("ok"); } }',
        timeout=4,
        enable_trace=False,
        compile_timeout=4,
    )
    return probe.status == "ok"


def _is_cpp_usable() -> bool:
    if not shutil.which("g++"):
        return False
    probe = execute_cpp(
        '#include <iostream>\nint main() { std::cout << "ok"; return 0; }',
        timeout=4,
        enable_trace=False,
        compile_timeout=4,
    )
    return probe.status == "ok"


JAVA_USABLE = _is_java_usable()
CPP_USABLE = _is_cpp_usable()


# ---------------------------------------------------------------------------
# 1. Timeout Separation & Secret Isolation Unit Tests (always run)
# ---------------------------------------------------------------------------


def test_java_separates_compile_and_run_timeouts():
    """javac receives compile_timeout (default 30s) while java receives execution timeout."""
    calls = []

    def fake_run_subprocess(cmd, **kwargs):
        calls.append((cmd[0], kwargs.get("timeout_seconds")))
        if cmd[0] == "javac":
            return "", "", 0, False
        return "Hello\n", "", 0, False

    with patch("backend.app.execution.runner.run_subprocess", side_effect=fake_run_subprocess):
        res = execute_java(
            'public class Main { public static void main(String[] args) { System.out.println("Hello"); } }',
            timeout=3,
            enable_trace=False,
        )

    assert res.status == "ok"
    assert calls[0] == ("javac", 30)
    assert calls[1] == ("java", 3)


def test_cpp_separates_compile_and_run_timeouts_and_uses_o0():
    """g++ uses -O0 and compile_timeout (default 25s) while binary uses execution timeout."""
    calls = []

    def fake_run_subprocess(cmd, **kwargs):
        calls.append((cmd, kwargs.get("timeout_seconds")))
        if cmd[0] == "g++":
            return "", "", 0, False
        return "Hello\n", "", 0, False

    with patch("backend.app.execution.runner.run_subprocess", side_effect=fake_run_subprocess):
        res = execute_cpp(
            '#include <iostream>\nint main() { std::cout << "Hello"; return 0; }',
            timeout=4,
            enable_trace=False,
        )

    assert res.status == "ok"
    assert calls[0][0][0] == "g++"
    assert "-O0" in calls[0][0]
    assert calls[0][1] == 25
    assert calls[1][1] == 4


def test_python_traced_subprocess_does_not_receive_secrets():
    """Traced Python execution must not inherit DATABASE_URL, SECRET_KEY, or API keys."""
    code = """
import os
print("DB:", os.environ.get("DATABASE_URL", "NONE"))
print("SECRET:", os.environ.get("SECRET_KEY", "NONE"))
"""
    with patch.dict(
        os.environ,
        {"DATABASE_URL": "postgres://secret", "SECRET_KEY": "top-secret-key"},
    ):
        res = execute_python(code, enable_trace=True)

    assert res.status == "ok"
    assert "DB: NONE" in res.stdout
    assert "SECRET: NONE" in res.stdout


def test_playground_runtimes_endpoint_auth_and_payload():
    """GET /playground/runtimes requires auth and returns safe runtime diagnostics."""
    with patch.object(VideoService, "resume_uncompleted_jobs"):
        app = create_app()
        mock_db = MagicMock()
        app.dependency_overrides[get_db] = lambda: mock_db

        with TestClient(app) as client:
            unauth = client.get("/playground/runtimes")
            assert unauth.status_code == 401

            fake_user = User(
                email="diag@example.com",
                name="Diag User",
                password_hash="fakehash",
            )
            fake_user.id = "44444444-4444-4444-4444-444444444444"
            token = create_access_token(str(fake_user.id))

            mock_diag = {
                "python": {"available": True, "version": "Python 3.11.9"},
                "java": {"available": True, "compiler_available": True, "runtime_available": True, "version": "javac 21"},
                "cpp": {"available": True, "version": "g++ 12.2.0"},
            }
            with (
                patch("backend.app.core.dependencies.UserRepository.get_by_id", return_value=fake_user),
                patch("backend.app.api.playground.get_runtime_diagnostics", return_value=mock_diag),
            ):
                res = client.get("/playground/runtimes", headers={"Authorization": f"Bearer {token}"})
                assert res.status_code == 200
                data = res.json()
                assert data["python"]["available"] is True
                assert "java" in data
                assert "cpp" in data


# ---------------------------------------------------------------------------
# 2. Python Matrix (with and without tracing)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_hello_world(enable_trace: bool):
    res = execute_code("python", 'print("Hello World")', enable_trace=enable_trace)
    assert res.status == "ok"
    assert "Hello World" in res.stdout
    assert res.exit_code == 0


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_array_operations(enable_trace: bool):
    code = """
arr = [5, 2, 9, 1]
arr.sort()
total = sum(arr)
print(arr, total)
"""
    res = execute_code("python", code, enable_trace=enable_trace)
    assert res.status == "ok"
    assert "[1, 2, 5, 9] 17" in res.stdout
    if enable_trace:
        assert res.trace_available is True


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_recursive_factorial(enable_trace: bool):
    code = """
def fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)
print(fact(5))
"""
    res = execute_code("python", code, enable_trace=enable_trace)
    assert res.status == "ok"
    assert "120" in res.stdout


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_bfs_dfs(enable_trace: bool):
    code = """
from collections import deque
graph = {0: [1, 2], 1: [3], 2: [3], 3: []}
visited = set([0])
q = deque([0])
order = []
while q:
    node = q.popleft()
    order.append(node)
    for nxt in graph[node]:
        if nxt not in visited:
            visited.add(nxt)
            q.append(nxt)
print(order)
"""
    res = execute_code("python", code, enable_trace=enable_trace)
    assert res.status == "ok"
    assert "[0, 1, 2, 3]" in res.stdout


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_infinite_loop_timeout(enable_trace: bool):
    res = execute_code("python", "while True:\n    pass", timeout=2, enable_trace=enable_trace)
    assert res.status == "timeout"
    assert res.timed_out is True


@pytest.mark.parametrize("enable_trace", [False, True])
def test_python_matrix_syntax_error(enable_trace: bool):
    res = execute_code("python", "def broken(:\n    pass", enable_trace=enable_trace)
    assert res.status == "compile_error"
    assert res.exit_code != 0


# ---------------------------------------------------------------------------
# 3. Java Matrix (with and without tracing)
# ---------------------------------------------------------------------------

JAVA_CASES = [
    (
        "hello_world",
        'public class Main { public static void main(String[] args) { System.out.println("Hello Java"); } }',
        "Hello Java",
    ),
    (
        "array_traversal",
        """
public class Main {
    public static void main(String[] args) {
        int[] arr = {2, 4, 6, 8};
        int sum = 0;
        for (int i = 0; i < arr.length; i++) {
            sum += arr[i];
        }
        System.out.println(sum);
    }
}
""",
        "20",
    ),
    (
        "binary_search",
        """
public class Main {
    public static void main(String[] args) {
        int[] arr = {1, 3, 5, 7, 9};
        int target = 7, l = 0, r = arr.length - 1, ans = -1;
        while (l <= r) {
            int mid = l + (r - l) / 2;
            if (arr[mid] == target) { ans = mid; break; }
            if (arr[mid] < target) l = mid + 1;
            else r = mid - 1;
        }
        System.out.println(ans);
    }
}
""",
        "3",
    ),
    (
        "recursive_factorial",
        """
public class Main {
    static int fact(int n) {
        if (n <= 1) return 1;
        return n * fact(n - 1);
    }
    public static void main(String[] args) {
        System.out.println(fact(5));
    }
}
""",
        "120",
    ),
    (
        "recursive_tree_traversal",
        """
public class Main {
    static class TreeNode {
        int val;
        TreeNode left, right;
        TreeNode(int v) { val = v; }
    }
    static void inorder(TreeNode root) {
        if (root == null) return;
        inorder(root.left);
        System.out.print(root.val + " ");
        inorder(root.right);
    }
    public static void main(String[] args) {
        TreeNode root = new TreeNode(2);
        root.left = new TreeNode(1);
        root.right = new TreeNode(3);
        inorder(root);
    }
}
""",
        "1 2 3",
    ),
    (
        "bfs",
        """
import java.util.*;
public class Main {
    public static void main(String[] args) {
        int[][] adj = {{1, 2}, {3}, {3}, {}};
        boolean[] vis = new boolean[4];
        Queue<Integer> q = new LinkedList<>();
        q.add(0);
        vis[0] = true;
        StringBuilder sb = new StringBuilder();
        while (!q.isEmpty()) {
            int u = q.poll();
            sb.append(u).append(" ");
            for (int v : adj[u]) {
                if (!vis[v]) { vis[v] = true; q.add(v); }
            }
        }
        System.out.println(sb.toString().trim());
    }
}
""",
        "0 1 2 3",
    ),
    (
        "dfs",
        """
public class Main {
    static void dfs(int u, int[][] adj, boolean[] vis) {
        vis[u] = true;
        System.out.print(u + " ");
        for (int v : adj[u]) {
            if (!vis[v]) dfs(v, adj, vis);
        }
    }
    public static void main(String[] args) {
        int[][] adj = {{1, 2}, {3}, {}, {}};
        boolean[] vis = new boolean[4];
        dfs(0, adj, vis);
    }
}
""",
        "0 1 3 2",
    ),
    (
        "dijkstra",
        """
import java.util.*;
public class Main {
    public static void main(String[] args) {
        int n = 3;
        int[][] edges = {{0, 1, 4}, {0, 2, 1}, {2, 1, 2}};
        int[] dist = {0, 9999, 9999};
        for (int k = 0; k < n; k++) {
            for (int[] e : edges) {
                if (dist[e[0]] + e[2] < dist[e[1]]) dist[e[1]] = dist[e[0]] + e[2];
            }
        }
        System.out.println(dist[1]);
    }
}
""",
        "3",
    ),
]


@pytest.mark.skipif(not JAVA_USABLE, reason="javac/java not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
@pytest.mark.parametrize("name,code,expected", JAVA_CASES, ids=[c[0] for c in JAVA_CASES])
def test_java_matrix_programs(name: str, code: str, expected: str, enable_trace: bool):
    res = execute_code("java", code, timeout=10, enable_trace=enable_trace)
    assert res.status == "ok", f"{name} failed: {res.stderr}"
    assert expected in res.stdout
    assert res.exit_code == 0


@pytest.mark.skipif(not JAVA_USABLE, reason="javac/java not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
def test_java_matrix_infinite_loop_timeout(enable_trace: bool):
    code = "public class Main { public static void main(String[] args) { while (true) {} } }"
    res = execute_code("java", code, timeout=2, enable_trace=enable_trace)
    assert res.status == "timeout"
    assert res.timed_out is True


@pytest.mark.skipif(not JAVA_USABLE, reason="javac/java not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
def test_java_matrix_compile_error(enable_trace: bool):
    code = 'public class Main { public static void main(String[] args) { int x = "bad"; } }'
    res = execute_code("java", code, timeout=10, enable_trace=enable_trace)
    assert res.status == "compile_error"
    assert res.exit_code != 0


# ---------------------------------------------------------------------------
# 4. C++ Matrix (with and without tracing)
# ---------------------------------------------------------------------------

CPP_CASES = [
    (
        "hello_world",
        '#include <iostream>\nint main() { std::cout << "Hello C++" << std::endl; return 0; }',
        "Hello C++",
    ),
    (
        "array_operations",
        """
#include <iostream>
#include <vector>
#include <algorithm>
int main() {
    std::vector<int> v = {4, 1, 3, 2};
    std::sort(v.begin(), v.end());
    int s = 0;
    for (int x : v) s += x;
    std::cout << v[0] << " " << s << std::endl;
    return 0;
}
""",
        "1 10",
    ),
    (
        "recursive_factorial",
        """
#include <iostream>
int fact(int n) {
    if (n <= 1) return 1;
    return n * fact(n - 1);
}
int main() {
    std::cout << fact(5) << std::endl;
    return 0;
}
""",
        "120",
    ),
    (
        "bfs_dfs",
        """
#include <iostream>
#include <vector>
#include <queue>
int main() {
    std::vector<std::vector<int>> adj = {{1, 2}, {3}, {3}, {}};
    std::vector<int> vis(4, 0);
    std::queue<int> q;
    q.push(0);
    vis[0] = 1;
    while (!q.empty()) {
        int u = q.front();
        q.pop();
        std::cout << u << " ";
        for (int v : adj[u]) {
            if (!vis[v]) { vis[v] = 1; q.push(v); }
        }
    }
    return 0;
}
""",
        "0 1 2 3",
    ),
]


@pytest.mark.skipif(not CPP_USABLE, reason="g++ not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
@pytest.mark.parametrize("name,code,expected", CPP_CASES, ids=[c[0] for c in CPP_CASES])
def test_cpp_matrix_programs(name: str, code: str, expected: str, enable_trace: bool):
    res = execute_code("cpp", code, timeout=10, enable_trace=enable_trace)
    assert res.status == "ok", f"{name} failed: {res.stderr}"
    assert expected in res.stdout
    assert res.exit_code == 0


@pytest.mark.skipif(not CPP_USABLE, reason="g++ not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
def test_cpp_matrix_infinite_loop_timeout(enable_trace: bool):
    code = "int main() { while (true) {} return 0; }"
    res = execute_code("cpp", code, timeout=2, enable_trace=enable_trace)
    assert res.status == "timeout"
    assert res.timed_out is True


@pytest.mark.skipif(not CPP_USABLE, reason="g++ not usable in this environment")
@pytest.mark.parametrize("enable_trace", [False, True])
def test_cpp_matrix_compile_error(enable_trace: bool):
    code = "int main() { invalid syntax; }"
    res = execute_code("cpp", code, timeout=10, enable_trace=enable_trace)
    assert res.status == "compile_error"
    assert res.exit_code != 0
