"""Table topology shared by automatic sizing, pagination and plotted borders."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    bottom: int  # Exclusive limits in the source matrix.
    right: int
    text: str


def cells(rows):
    """Keep the source values under a span so that splitting is lossless."""
    n = len(rows[0])
    if not 2 <= n <= 12 or any(len(row) != n for row in rows):
        raise ValueError('表格需有 2 至 12 列，每行列数相同。')
    grid = [[None]*n for _ in rows]
    for r,row in enumerate(rows):
        for c,text in enumerate(row):
            tag = re.match(r'@并([0-9]{1,4})x([0-9]{1,2}):',text)
            if grid[r][c] and not tag:
                continue
            h,w = map(int,tag.groups()) if tag else (1,1)
            if not h or not w or r+h > len(rows) or c+w > n:
                raise ValueError(f'第 {r+1} 行第 {c+1} 列的合并范围超出表格。')
            parts = [text[tag.end():].strip() if tag else text]
            for i in range(r,r+h):
                for j in range(c,c+w):
                    if grid[i][j]:
                        raise ValueError('合并单元格的范围重叠，请先拆分。')
                    if (i,j) != (r,c):
                        parts.append(rows[i][j])
            cell = Cell(r,c,r+h,c+w,' '.join(filter(None,parts)))
            for i in range(r,r+h):
                for j in range(c,c+w):
                    grid[i][j] = cell
    return grid


def row_groups(grid):
    """Cut only where no vertical span crosses the page boundary."""
    first = end = 0
    for i,row in enumerate(grid,1):
        end = max(end, max(cell.bottom for cell in row))
        if i == end:
            yield range(first,end)
            first = end


def segments(edges, visible):
    """Coalesce adjacent stretches to avoid unnecessary pen lifts."""
    start = None
    for i,draw in enumerate(visible):
        if draw and start is None:
            start = edges[i]
        elif not draw and start is not None:
            yield start,edges[i]
            start = None
    if start is not None:
        yield start,edges[-1]
