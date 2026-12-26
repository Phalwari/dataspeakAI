output "vpc_id" {
  value = aws_vpc.dataspeak.id
}

output "private_subnet_ids" {
  value = aws_subnet.private[*].id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}

output "eks_nodes_security_group_id" {
  value = aws_security_group.eks_nodes.id
}

output "data_plane_security_group_id" {
  value = aws_security_group.data_plane.id
}
