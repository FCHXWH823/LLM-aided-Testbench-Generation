module selectable_alu (
    input wire [3:0] a,
    input wire [3:0] b,
    input wire [1:0] op,
    output reg [3:0] y
);
    always @* begin
        case (op)
            0: y = a + b;
            1: y = a - b;
            2: y = a & b;
            3: y = a ^ b;
        endcase
    end
endmodule
