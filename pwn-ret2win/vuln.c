// vuln.c
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

void win(void) {                       // 正常情况下永远不会被调用
    puts(">>> win() 被执行：控制流被劫持了！<<<");
    exit(0);
}

void vulnerable(void) {
    char buf[16];
    read(0, buf, 64);                  // 故意允许写 64 字节 → 溢出点
    printf("收到: %s\n", buf);
}

int main(void) {
    vulnerable();
    puts("正常返回 main");
    return 0;
}
